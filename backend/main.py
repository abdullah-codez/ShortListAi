import os
import uuid
import asyncio
import logging
import time as _time
from collections import deque, defaultdict
from typing import Dict, Any, Optional, Set
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, Form, WebSocket, WebSocketDisconnect, HTTPException, Response, Cookie, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.config import settings, PROJECT_ROOT
from backend.schemas.resume import StretchLevel, ResumeAST
from backend.schemas.job import ResumeJob, JobStatus, FeedbackSubmission
from backend.db.supabase_client import db
from backend.pipeline import run_pipeline
from backend.renderer.latex_renderer import renderer

logger = logging.getLogger(__name__)

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Multi-Agent ATS-Ready Resume Builder API grounded in r/EngineeringResumes"
)

# CORS: an explicit allow-list. allow_origins=["*"] together with
# allow_credentials=True makes Starlette reflect *any* Origin back with
# Access-Control-Allow-Credentials: true, i.e. every website could make
# credentialed calls with the visitor's session cookie.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Upload limits (the "Max 10MB" shown in the UI was previously only enforced client-side)
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
ALLOWED_UPLOAD_EXTENSIONS = {"pdf", "docx", "txt"}
MAX_JD_CHARS = 50_000
MAX_CONTEXT_CHARS = 10_000

# Active WebSocket connections for live pipeline progress
active_websockets: Dict[str, list[WebSocket]] = {}

# Strong references to fire-and-forget tasks. asyncio only keeps weak
# references to tasks, so an un-referenced pipeline task can be garbage
# collected mid-run ("Task was destroyed but it is pending").
_background_tasks: Set[asyncio.Task] = set()


def _spawn(coro) -> asyncio.Task:
    task = asyncio.create_task(coro)
    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)
    return task


# Simple in-memory rolling-window rate limiter for the recompile endpoint.
# Prevents an attacker (or a runaway client) from flooding the server with
# LaTeX compilations. A legitimate editor debounces at ~1 req/sec, so the
# window below never affects real usage.
_RECOMPILE_WINDOW_SEC = 60
_RECOMPILE_MAX_PER_WINDOW = 60
_recompile_hits: Dict[str, deque] = defaultdict(deque)


def _check_recompile_rate_limit(session_token: str) -> None:
    now = _time.monotonic()
    # Drop idle sessions so the limiter itself does not grow without bound.
    for tok in [t for t, h in _recompile_hits.items() if t != session_token and (not h or now - h[-1] > _RECOMPILE_WINDOW_SEC)]:
        del _recompile_hits[tok]
    hits = _recompile_hits[session_token]
    while hits and now - hits[0] > _RECOMPILE_WINDOW_SEC:
        hits.popleft()
    if len(hits) >= _RECOMPILE_MAX_PER_WINDOW:
        raise HTTPException(
            status_code=429,
            detail="Too many recompile requests. Please slow down and try again shortly."
        )
    hits.append(now)


def get_or_set_session_token(session_token: Optional[str] = Cookie(None)) -> str:
    if not session_token:
        return str(uuid.uuid4())
    return session_token


def _set_session_cookie(response: Response, session_token: str) -> None:
    response.set_cookie(key="session_token", value=session_token, httponly=True, samesite="lax",
                        max_age=60 * 60 * 24 * 365)


def _validate_job_id(job_id: str) -> None:
    """Job ids are server-issued UUIDs; reject anything else before it is used
    to build a filesystem path."""
    try:
        uuid.UUID(job_id)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=404, detail="Job not found")


def _authorize(job: Optional[ResumeJob], session_token: str) -> None:
    # Only the session that created the job may read or modify it. Legacy jobs
    # with no owner recorded remain accessible for backward compatibility.
    if job and job.session_token and job.session_token != session_token:
        raise HTTPException(status_code=403, detail="Not authorized to access this job")


def _public_job(job: ResumeJob) -> Dict[str, Any]:
    # Never echo the owner's session token (it would let anyone holding the
    # job id impersonate the owner) or absolute server file paths.
    return job.model_dump(mode="json", exclude={"session_token", "output_pdf_path", "output_tex_path"})


@app.get("/api/v1/health")
def health_check():
    from backend.agents.llm_client import llm_gateway
    return {
        "status": "ok",
        "version": settings.VERSION,
        # Lets you confirm the .env was picked up (no secrets exposed).
        "llm": "deepseek" if llm_gateway.enabled else "deterministic-fallback",
        "persistence": "supabase" if db.persistent else "in-memory",
    }


@app.get("/api/v1/session/status")
def session_status(response: Response, session_token: str = Depends(get_or_set_session_token)):
    # Persist the token: without the cookie every status call minted a new,
    # throwaway token, so the frontend held a token that never matched the
    # one later used for generation/feedback.
    _set_session_cookie(response, session_token)
    session = db.get_or_create_session(session_token)
    count = session.get("generation_count", 0)
    limit = settings.BETA_MAX_GENERATIONS
    return {
        "session_token": session_token,
        "generation_count": count,
        "max_generations": limit,
        "can_generate": count < limit,
        "message": "Quota available" if count < limit else f"Beta limit reached ({limit} generations). Please provide feedback to help us improve!"
    }


@app.post("/api/v1/jobs")
async def create_resume_job(
    response: Response,
    resume_file: UploadFile = File(...),
    jd_text: str = Form(...),
    candidate_context: str = Form(""),
    stretch_level: StretchLevel = Form(StretchLevel.moderate),
    session_token: str = Depends(get_or_set_session_token)
):
    # Set session cookie if not present
    _set_session_cookie(response, session_token)

    # Validate inputs BEFORE charging quota
    filename = resume_file.filename or "resume.pdf"
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext not in ALLOWED_UPLOAD_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Unsupported file type. Please upload a PDF, DOCX, or TXT resume.")
    file_bytes = await resume_file.read(MAX_UPLOAD_BYTES + 1)
    if len(file_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Resume file is too large (max 10MB).")
    if not file_bytes:
        raise HTTPException(status_code=400, detail="The uploaded resume file is empty.")
    if not jd_text.strip():
        raise HTTPException(status_code=400, detail="Please provide the target job description.")
    if len(jd_text) > MAX_JD_CHARS or len(candidate_context) > MAX_CONTEXT_CHARS:
        raise HTTPException(status_code=413, detail="Job description or context is too long.")

    # Check Beta Quota
    session = db.get_or_create_session(session_token)
    count = session.get("generation_count", 0)
    if count >= settings.BETA_MAX_GENERATIONS:
        raise HTTPException(
            status_code=429,
            detail={
                "error": "Beta limit reached",
                "message": f"The beta version allows {settings.BETA_MAX_GENERATIONS} free resume generations per day. Please fill out our brief feedback form to help us refine the system!",
                "feedback_required": True
            }
        )

    # Charge the quota now (prevents parallel requests from exceeding it);
    # it is refunded below if the pipeline fails.
    db.increment_generation_count(session_token)

    job_id = str(uuid.uuid4())

    # Callback to push live progress to WebSocket subscribers
    def on_progress(stage: str, pct: int, msg: str):
        if job_id in active_websockets:
            payload = {"stage": stage, "pct": pct, "message": msg}
            for ws in list(active_websockets[job_id]):
                _spawn(_safe_send(job_id, ws, payload))

    # Initialize Job (bound to the creating session for later authorization)
    job = ResumeJob(
        id=job_id,
        session_token=session_token,
        status=JobStatus.pending,
        stretch_level=stretch_level,
        jd_text=jd_text,
        candidate_context=candidate_context
    )
    db.save_job(job)

    async def _run_and_settle_quota():
        try:
            result = await run_pipeline(
                job_id=job_id,
                file_bytes=file_bytes,
                filename=filename,
                jd_text=jd_text,
                candidate_context=candidate_context,
                stretch_level=stretch_level,
                progress_callback=on_progress
            )
            failed = result.status == JobStatus.failed
        except Exception:
            logger.exception(f"Pipeline crashed for job {job_id}")
            failed = True
        if failed:
            # A failed run should not consume one of the user's generations.
            db.decrement_generation_count(session_token)

    # Execute pipeline asynchronously in background
    _spawn(_run_and_settle_quota())

    return {
        "job_id": job_id,
        "session_token": session_token,
        "status": "pending",
        "message": "Pipeline initiated"
    }


async def _safe_send(job_id: str, ws: WebSocket, payload: Dict[str, Any]) -> None:
    try:
        await ws.send_json(payload)
    except Exception:
        # Client went away without a clean close: prune it.
        conns = active_websockets.get(job_id)
        if conns and ws in conns:
            conns.remove(ws)
            if not conns:
                active_websockets.pop(job_id, None)


@app.get("/api/v1/jobs/{job_id}")
def get_job(job_id: str, session_token: str = Depends(get_or_set_session_token)):
    _validate_job_id(job_id)
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    _authorize(job, session_token)
    return _public_job(job)


_STAGE_PCT = {
    JobStatus.pending: 5, JobStatus.parsing: 10, JobStatus.analyzing_jd: 15,
    JobStatus.gap_analysis: 45, JobStatus.rewriting: 70, JobStatus.linting: 88,
    JobStatus.rendering: 95, JobStatus.done: 100, JobStatus.failed: 100,
}


@app.websocket("/api/v1/jobs/{job_id}/stream")
async def websocket_job_stream(websocket: WebSocket, job_id: str):
    await websocket.accept()
    if job_id not in active_websockets:
        active_websockets[job_id] = []
    active_websockets[job_id].append(websocket)

    try:
        # Immediately send current status (covers a pipeline that finished
        # or failed before the socket connected).
        job = db.get_job(job_id)
        if job:
            if job.status == JobStatus.failed:
                msg = f"Error: {job.error_message}" if job.error_message else "Pipeline failed."
            else:
                msg = f"Job is currently {job.status.value}"
            await websocket.send_json({
                "stage": job.status.value,
                "pct": _STAGE_PCT.get(job.status, 50),
                "message": msg
            })

        while True:
            # Keep socket alive
            await websocket.receive_text()
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        conns = active_websockets.get(job_id)
        if conns and websocket in conns:
            conns.remove(websocket)
        if conns is not None and not conns:
            active_websockets.pop(job_id, None)


def _ensure_outputs(job_id: str, job: Optional[ResumeJob]) -> None:
    """Rebuilds resume.tex/resume.pdf from the persisted AST when they are
    missing on disk. Jobs persist in Supabase, but generated files live on the
    local disk, which a redeploy or a new container does not keep."""
    if not job or not job.final_resume_ast or job.status != JobStatus.done:
        return
    job_dir = settings.OUTPUT_DIR / job_id
    if (job_dir / "resume.pdf").exists() and (job_dir / "resume.tex").exists():
        return
    logger.info(f"Outputs for job {job_id} missing on disk; recompiling from stored AST.")
    tex_path, pdf_path, _err = renderer.compile_pdf(job_id, job.final_resume_ast)
    job.output_tex_path = tex_path
    job.output_pdf_path = pdf_path
    db.save_job(job)


@app.get("/api/v1/jobs/{job_id}/download/{fmt}")
def download_resume(job_id: str, fmt: str, session_token: str = Depends(get_or_set_session_token)):
    _validate_job_id(job_id)
    job = db.get_job(job_id)
    _authorize(job, session_token)
    _ensure_outputs(job_id, job)
    job_dir = settings.OUTPUT_DIR / job_id
    pdf_on_disk = job_dir / "resume.pdf"
    tex_on_disk = job_dir / "resume.tex"

    if fmt == "pdf":
        target_path = None
        if job and job.output_pdf_path and Path(job.output_pdf_path).exists():
            target_path = job.output_pdf_path
        elif pdf_on_disk.exists():
            target_path = str(pdf_on_disk)

        if target_path:
            return FileResponse(
                path=target_path,
                filename="ATS_Resume.pdf",
                media_type="application/pdf"
            )
        else:
            raise HTTPException(
                status_code=404,
                detail="PDF not compiled yet. Download LaTeX source instead."
            )
    elif fmt in ["tex", "latex"]:
        target_path = None
        if job and job.output_tex_path and Path(job.output_tex_path).exists():
            target_path = job.output_tex_path
        elif tex_on_disk.exists():
            target_path = str(tex_on_disk)

        if target_path:
            return FileResponse(
                path=target_path,
                filename="ATS_Resume.tex",
                media_type="text/x-tex"
            )
        else:
            raise HTTPException(status_code=404, detail="LaTeX file not found")
    else:
        raise HTTPException(status_code=400, detail="Invalid format requested (pdf or tex)")


@app.post("/api/v1/feedback")
def submit_feedback(submission: FeedbackSubmission):
    db.submit_feedback(submission)
    return {
        "success": True,
        "message": "Thank you for your feedback! Honest reviews help us improve the system, and your email has been noted for early-access incentives upon full release."
    }


def _render_previews(job_id: str, pdf_path: str) -> int:
    """Renders page_N.png previews; returns the page count."""
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf_path)
    try:
        page_count = len(doc)
        job_dir = settings.OUTPUT_DIR / job_id
        for i in range(page_count):
            doc[i].render(scale=2.0).to_pil().save(str(job_dir / f"page_{i+1}.png"))
        return page_count
    finally:
        # Release the file handle (on Windows an open handle blocks the next
        # recompile from replacing resume.pdf).
        doc.close()


@app.post("/api/v1/jobs/{job_id}/ast")
def update_resume_ast(
    job_id: str,
    payload: Dict[str, Any],
    session_token: str = Depends(get_or_set_session_token)
):
    _validate_job_id(job_id)
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    # Authorization: only the session that created the job may mutate/recompile it.
    _authorize(job, session_token)

    # Throttle compilations to prevent resource-exhaustion abuse.
    _check_recompile_rate_limit(session_token)

    ast_data = payload.get("ast", payload)
    try:
        updated_ast = ResumeAST.model_validate(ast_data)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Invalid ResumeAST payload: {e}")

    # Re-compile PDF using Tectonic / LaTeX engine
    tex_path, pdf_path, compile_err = renderer.compile_pdf(job_id, updated_ast)
    job.final_resume_ast = updated_ast
    job.output_tex_path = tex_path
    job.output_pdf_path = pdf_path
    job.updated_at = datetime.utcnow()

    # Generate high-resolution preview images with pypdfium2
    preview_images = []
    page_count = 0
    if pdf_path and Path(pdf_path).exists():
        try:
            page_count = _render_previews(job_id, pdf_path)
            preview_images = [f"/api/v1/jobs/{job_id}/preview/page/{i+1}" for i in range(page_count)]
        except Exception as e:
            logger.warning(f"Error generating preview images: {e}")
    job.page_count = max(page_count, 1)
    db.save_job(job)

    ts = int(datetime.utcnow().timestamp() * 1000)
    return {
        "success": True,
        "job_id": job_id,
        "page_count": max(page_count, 1),
        "pdf_url": f"/api/v1/jobs/{job_id}/download/pdf?v={ts}",
        "tex_url": f"/api/v1/jobs/{job_id}/download/tex?v={ts}",
        "preview_images": [f"{url}?v={ts}" for url in preview_images],
        "error": compile_err
    }


@app.get("/api/v1/jobs/{job_id}/preview/page/{page_idx}")
def get_preview_page(job_id: str, page_idx: int, session_token: str = Depends(get_or_set_session_token)):
    _validate_job_id(job_id)
    job = db.get_job(job_id)
    _authorize(job, session_token)
    if page_idx < 1:
        raise HTTPException(status_code=404, detail="Preview page image not found")
    job_dir = settings.OUTPUT_DIR / job_id
    img_path = job_dir / f"page_{page_idx}.png"
    if img_path.exists():
        return FileResponse(path=str(img_path), media_type="image/png")

    # If image does not exist yet, generate dynamically from PDF (rebuilding
    # the PDF itself first if this host never had it).
    _ensure_outputs(job_id, job)
    pdf_path = job_dir / "resume.pdf"
    if pdf_path.exists():
        try:
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(str(pdf_path))
            try:
                if 1 <= page_idx <= len(doc):
                    doc[page_idx - 1].render(scale=2.0).to_pil().save(str(img_path))
            finally:
                doc.close()
            if img_path.exists():
                return FileResponse(path=str(img_path), media_type="image/png")
        except Exception as e:
            logger.error(f"Error on-demand rendering preview page {page_idx}: {e}")

    raise HTTPException(status_code=404, detail="Preview page image not found")


# Mount built frontend static files if available
frontend_dist = PROJECT_ROOT / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
