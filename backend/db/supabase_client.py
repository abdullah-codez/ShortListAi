import atexit
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Optional, Dict, Any
from datetime import datetime
from backend.config import settings
from backend.schemas.job import ResumeJob, FeedbackSubmission

logger = logging.getLogger(__name__)

# Upper bound on jobs kept in the in-process cache (oldest finished jobs are
# evicted first). With Supabase enabled an evicted job is simply re-fetched.
MAX_LOCAL_JOBS = 500


class DatabaseService:
    """
    Database service with dual-mode support:
    1. Hosted Supabase (SUPABASE_URL + SUPABASE_SERVICE_ROLE_KEY): sessions,
       quota, jobs and feedback persist across restarts. Tables are created
       by backend/db/schema.sql.
    2. In-memory fallback for local development (lost on restart).

    Generated PDFs/previews live on disk under storage/outputs and are treated
    as a cache: when they are missing (new container, wiped disk) the API
    rebuilds them from the persisted final_resume_ast.
    """
    def __init__(self):
        self.supabase = None
        self.local_jobs: Dict[str, ResumeJob] = {}
        self.local_sessions: Dict[str, Dict[str, Any]] = {}
        self.local_feedback: list = []
        # Job upserts happen ~10 times per pipeline run, on the event loop.
        # A single worker keeps them off the loop while preserving their order.
        self._writer: Optional[ThreadPoolExecutor] = None

        if settings.SUPABASE_URL and settings.SUPABASE_SERVICE_ROLE_KEY:
            try:
                from supabase import create_client
                self.supabase = create_client(settings.SUPABASE_URL, settings.SUPABASE_SERVICE_ROLE_KEY)
                self._writer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="supabase-writer")
                atexit.register(self._writer.shutdown, wait=True)
                logger.info("Supabase persistence enabled.")
            except ImportError:
                logger.error("SUPABASE_URL is set but the 'supabase' package is not installed "
                             "(pip install -r backend/requirements.txt). Using in-memory storage.")
            except Exception as e:
                logger.error(f"Failed to initialise Supabase client: {e}. Using in-memory storage.")
                self.supabase = None
        else:
            logger.info("Supabase credentials not set. Using in-memory storage (data is lost on restart).")

    @property
    def persistent(self) -> bool:
        return self.supabase is not None

    # --- Beta Session Management ---
    @staticmethod
    def _is_stale_day(last_used: Any) -> bool:
        """True when the session's quota window is from a previous (UTC) day."""
        if not last_used:
            return False
        try:
            if isinstance(last_used, str):
                last_used = datetime.fromisoformat(last_used.replace("Z", "+00:00"))
            return last_used.date() < datetime.utcnow().date()
        except Exception:
            return False

    def get_or_create_session(self, session_token: str) -> Dict[str, Any]:
        if self.supabase:
            try:
                res = self.supabase.table("beta_sessions").select("*").eq("session_token", session_token).execute()
                if res.data:
                    sess = res.data[0]
                    if self._is_stale_day(sess.get("last_used_at")):
                        sess["generation_count"] = 0
                        self.supabase.table("beta_sessions").update({
                            "generation_count": 0,
                            "last_used_at": datetime.utcnow().isoformat()
                        }).eq("session_token", session_token).execute()
                    return sess
                new_session = {
                    "session_token": session_token,
                    "generation_count": 0,
                    "created_at": datetime.utcnow().isoformat(),
                    "last_used_at": datetime.utcnow().isoformat()
                }
                # upsert: two concurrent first requests must not fail on the PK.
                inserted = self.supabase.table("beta_sessions").upsert(new_session).execute()
                return inserted.data[0] if inserted.data else new_session
            except Exception as e:
                logger.error(f"Supabase session error: {e}")

        # Local fallback (also used if Supabase is temporarily unreachable)
        if session_token not in self.local_sessions:
            self.local_sessions[session_token] = {
                "session_token": session_token,
                "generation_count": 0,
                "created_at": datetime.utcnow(),
                "last_used_at": datetime.utcnow()
            }
        sess = self.local_sessions[session_token]
        if self._is_stale_day(sess.get("last_used_at")):
            sess["generation_count"] = 0
            sess["last_used_at"] = datetime.utcnow()
        return sess

    def _set_generation_count(self, session_token: str, new_count: int, touch: bool) -> None:
        if self.supabase:
            try:
                update: Dict[str, Any] = {"generation_count": new_count}
                if touch:
                    update["last_used_at"] = datetime.utcnow().isoformat()
                self.supabase.table("beta_sessions").update(update).eq("session_token", session_token).execute()
            except Exception as e:
                logger.error(f"Failed to update generation count in Supabase: {e}")
        if session_token in self.local_sessions:
            self.local_sessions[session_token]["generation_count"] = new_count
            if touch:
                self.local_sessions[session_token]["last_used_at"] = datetime.utcnow()

    def _adjust_remote(self, session_token: str, delta: int) -> Optional[int]:
        """Atomic +/- via the adjust_generation_count SQL function (schema.sql).
        Returns None if the function is unavailable, so callers fall back to
        read-then-write."""
        try:
            res = self.supabase.rpc(
                "adjust_generation_count", {"p_session_token": session_token, "p_delta": delta}
            ).execute()
            data = res.data
            if isinstance(data, list):
                data = data[0] if data else None
            if isinstance(data, dict):
                data = next(iter(data.values()), None)
            return int(data) if data is not None else None
        except Exception as e:
            logger.warning(f"adjust_generation_count RPC failed ({e}); using non-atomic update.")
            return None

    def _adjust(self, session_token: str, delta: int) -> int:
        # Ensures the row exists and applies the daily reset first.
        session = self.get_or_create_session(session_token)
        if self.supabase:
            new_count = self._adjust_remote(session_token, delta)
            if new_count is not None:
                if session_token in self.local_sessions:
                    self.local_sessions[session_token]["generation_count"] = new_count
                return new_count
        new_count = max(0, session.get("generation_count", 0) + delta)
        self._set_generation_count(session_token, new_count, touch=delta > 0)
        return new_count

    def increment_generation_count(self, session_token: str) -> int:
        return self._adjust(session_token, 1)

    def decrement_generation_count(self, session_token: str) -> int:
        """Refunds one generation (used when a pipeline run fails)."""
        return self._adjust(session_token, -1)

    # --- Job Management ---
    @staticmethod
    def _job_row(job: ResumeJob) -> Dict[str, Any]:
        # Columns mirror ResumeJob 1:1 (see schema.sql); mode="json" turns
        # enums/datetimes/nested models into JSON-safe values for jsonb.
        row = job.model_dump(mode="json")
        row["updated_at"] = datetime.utcnow().isoformat()
        return row

    def _upsert_job_row(self, row: Dict[str, Any]) -> None:
        try:
            self.supabase.table("resume_jobs").upsert(row).execute()
        except Exception as e:
            logger.error(f"Failed to persist job {row.get('id')} to Supabase: {e}")

    def save_job(self, job: ResumeJob) -> None:
        self.local_jobs[job.id] = job
        if len(self.local_jobs) > MAX_LOCAL_JOBS:
            oldest = sorted(self.local_jobs.values(), key=lambda j: j.updated_at)[: len(self.local_jobs) - MAX_LOCAL_JOBS]
            for old in oldest:
                if old.status in ("done", "failed") and old.id != job.id:
                    self.local_jobs.pop(old.id, None)
        if self.supabase:
            # Snapshot now (the job object keeps mutating), write in order.
            row = self._job_row(job)
            try:
                if self._writer:
                    self._writer.submit(self._upsert_job_row, row)
                    return
            except RuntimeError:
                pass  # writer already shut down (interpreter exit): write inline
            self._upsert_job_row(row)

    def get_job(self, job_id: str) -> Optional[ResumeJob]:
        if job_id in self.local_jobs:
            return self.local_jobs[job_id]
        if self.supabase:
            try:
                res = self.supabase.table("resume_jobs").select("*").eq("id", job_id).execute()
                if res.data:
                    job = ResumeJob.model_validate(res.data[0])
                    self.local_jobs[job.id] = job
                    return job
            except Exception as e:
                logger.error(f"Failed to fetch job from Supabase: {e}")
        return None

    # --- Feedback Submissions ---
    def submit_feedback(self, feedback: FeedbackSubmission) -> bool:
        self.local_feedback.append(feedback.model_dump())
        if self.supabase:
            try:
                self.supabase.table("feedback_submissions").insert({
                    "session_token": feedback.session_token,
                    "feedback_text": feedback.feedback_text,
                    "rating": feedback.rating,
                    "email": feedback.email,
                    "submitted_at": datetime.utcnow().isoformat()
                }).execute()
            except Exception as e:
                logger.error(f"Failed to save feedback to Supabase: {e}")
        return True

db = DatabaseService()
