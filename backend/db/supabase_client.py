import json
import logging
from typing import Optional, Dict, Any
from datetime import datetime
from backend.config import settings
from backend.schemas.job import ResumeJob, FeedbackSubmission

logger = logging.getLogger(__name__)

class DatabaseService:
    """
    Database service with dual-mode support:
    1. Supabase (when SUPABASE_URL and SUPABASE_KEY are provided)
    2. In-memory / file-backed fallback for local standalone testing & offline development
    """
    def __init__(self):
        self.supabase = None
        self.local_jobs: Dict[str, ResumeJob] = {}
        self.local_sessions: Dict[str, Dict[str, Any]] = {}
        self.local_feedback: list = []
        
        if settings.SUPABASE_URL and settings.SUPABASE_KEY:
            try:
                from supabase import create_client
                self.supabase = create_client(settings.SUPABASE_URL, settings.SUPABASE_KEY)
                logger.info("Connected to Supabase successfully.")
            except Exception as e:
                logger.warning(f"Failed to connect to Supabase: {e}. Falling back to local storage.")
                self.supabase = None
        else:
            logger.info("Supabase credentials not set. Using local in-memory storage.")

    # --- Beta Session Management ---
    def get_or_create_session(self, session_token: str) -> Dict[str, Any]:
        if self.supabase:
            try:
                res = self.supabase.table("beta_sessions").select("*").eq("session_token", session_token).execute()
                if res.data:
                    return res.data[0]
                else:
                    new_session = {
                        "session_token": session_token,
                        "generation_count": 0,
                        "created_at": datetime.utcnow().isoformat(),
                        "last_used_at": datetime.utcnow().isoformat()
                    }
                    inserted = self.supabase.table("beta_sessions").insert(new_session).execute()
                    return inserted.data[0] if inserted.data else new_session
            except Exception as e:
                logger.error(f"Supabase session error: {e}")
        
        # Local fallback
        if session_token not in self.local_sessions:
            self.local_sessions[session_token] = {
                "session_token": session_token,
                "generation_count": 0,
                "created_at": datetime.utcnow(),
                "last_used_at": datetime.utcnow()
            }
        return self.local_sessions[session_token]

    def increment_generation_count(self, session_token: str) -> int:
        session = self.get_or_create_session(session_token)
        new_count = session.get("generation_count", 0) + 1
        
        if self.supabase:
            try:
                self.supabase.table("beta_sessions").update({
                    "generation_count": new_count,
                    "last_used_at": datetime.utcnow().isoformat()
                }).eq("session_token", session_token).execute()
            except Exception as e:
                logger.error(f"Failed to update count in Supabase: {e}")
        
        if session_token in self.local_sessions:
            self.local_sessions[session_token]["generation_count"] = new_count
            self.local_sessions[session_token]["last_used_at"] = datetime.utcnow()
            
        return new_count

    # --- Job Management ---
    def save_job(self, job: ResumeJob) -> None:
        self.local_jobs[job.id] = job
        if self.supabase:
            try:
                data = {
                    "id": job.id,
                    "status": job.status.value,
                    "stretch_level": job.stretch_level.value,
                    "jd_text": job.jd_text,
                    "candidate_context": job.candidate_context,
                    "original_resume_ast": job.original_resume_ast.model_dump() if job.original_resume_ast else None,
                    "jd_analysis": job.jd_analysis.model_dump() if job.jd_analysis else None,
                    "final_resume_ast": job.final_resume_ast.model_dump() if job.final_resume_ast else None,
                    "lint_report": job.lint_report.model_dump() if job.lint_report else None,
                    "output_pdf_path": job.output_pdf_path,
                    "output_tex_path": job.output_tex_path,
                    "interview_warnings": job.interview_warnings,
                    "metric_placeholders": job.metric_placeholders,
                    "error_message": job.error_message,
                    "updated_at": datetime.utcnow().isoformat()
                }
                self.supabase.table("resume_jobs").upsert(data).execute()
            except Exception as e:
                logger.error(f"Failed to persist job to Supabase: {e}")

    def get_job(self, job_id: str) -> Optional[ResumeJob]:
        if job_id in self.local_jobs:
            return self.local_jobs[job_id]
        if self.supabase:
            try:
                res = self.supabase.table("resume_jobs").select("*").eq("id", job_id).execute()
                if res.data:
                    # Parse into ResumeJob model
                    data = res.data[0]
                    return ResumeJob.model_validate(data)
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
                return True
            except Exception as e:
                logger.error(f"Failed to save feedback to Supabase: {e}")
        return True

db = DatabaseService()

