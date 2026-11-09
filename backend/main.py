import os
import uuid
import asyncio
from typing import Dict, Any, Optional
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

app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    description="Multi-Agent ATS-Ready Resume Builder API grounded in r/EngineeringResumes"
)

# Enable CORS for React Frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # For beta dev, allows Vite / local / container ports
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Active WebSocket connections for live pipeline progress
active_websockets: Dict[str, list[WebSocket]] = {}

def get_or_set_session_token(session_token: Optional[str] = Cookie(None)) -> str:
    if not session_token:
        return str(uuid.uuid4())
    return session_token

@app.get("/api/v1/health")
def health_check():
    return {"status": "ok", "version": settings.VERSION}

@app.get("/api/v1/session/status")
def session_status(session_token: str = Depends(get_or_set_session_token)):
    session = db.get_or_create_session(session_token)
    count = session.get("generation_count", 0)
    limit = settings.BETA_MAX_GENERATIONS
    return {
        "session_token": session_token,
        "generation_count": count,
        "max_generations": limit,
        "can_generate": count < limit,
        "message": "Quota available" if count < limit else "Beta limit reached (2 generations). Please provide feedback to help us improve!"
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
    response.set_cookie(key="session_token", value=session_token, httponly=True, samesite="lax")

    # Check Beta Quota
    session = db.get_or_create_session(session_token)
    count = session.get("generation_count", 0)
    if count >= settings.BETA_MAX_GENERATIONS:
        raise HTTPException(
            status_code=429,
            detail={
                "error": "Beta limit reached",
                "message": "The beta version allows 2 free resume generations per day. Please fill out our brief feedback form to help us refine the system!",
                "feedback_required": True
            }
        )

    # Increment usage count
    db.increment_generation_count(session_token)

    job_id = str(uuid.uuid4())
    file_bytes = await resume_file.read()
    filename = resume_file.filename or "resume.pdf"

    # Callback to push live progress to WebSocket subscribers
    def on_progress(stage: str, pct: int, msg: str):
        if job_id in active_websockets:
            payload = {"stage": stage, "pct": pct, "message": msg}
            for ws in active_websockets[job_id]:
                asyncio.create_task(ws.send_json(payload))

    # Initialize Job
    job = ResumeJob(
        id=job_id,
        status=JobStatus.pending,
        stretch_level=stretch_level,
        jd_text=jd_text,
        candidate_context=candidate_context
    )
    db.save_job(job)

    # Execute pipeline asynchronously in background
    asyncio.create_task(run_pipeline(
        job_id=job_id,
        file_bytes=file_bytes,
        filename=filename,
        jd_text=jd_text,
        candidate_context=candidate_context,
        stretch_level=stretch_level,
        progress_callback=on_progress
    ))

    return {
        "job_id": job_id,
        "session_token": session_token,
        "status": "pending",
        "message": "Pipeline initiated"
    }

@app.get("/api/v1/jobs/{job_id}")
def get_job(job_id: str):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return job

@app.websocket("/api/v1/jobs/{job_id}/stream")
async def websocket_job_stream(websocket: WebSocket, job_id: str):
    await websocket.accept()
    if job_id not in active_websockets:
        active_websockets[job_id] = []
    active_websockets[job_id].append(websocket)

    # Immediately send current status
    job = db.get_job(job_id)
    if job:
        await websocket.send_json({
            "stage": job.status.value,
            "pct": 100 if job.status == JobStatus.done else 50,
            "message": f"Job is currently {job.status.value}"
        })

    try:
        while True:
            # Keep socket alive
            await websocket.receive_text()
    except WebSocketDisconnect:
        if job_id in active_websockets and websocket in active_websockets[job_id]:
            active_websockets[job_id].remove(websocket)

@app.get("/api/v1/jobs/{job_id}/download/{fmt}")
def download_resume(job_id: str, fmt: str):
    job = db.get_job(job_id)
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

@app.post("/api/v1/jobs/{job_id}/ast")
def update_resume_ast(job_id: str, payload: Dict[str, Any]):
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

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
    db.save_job(job)

    # Generate high-resolution preview images with pypdfium2
    preview_images = []
    page_count = 1
    if pdf_path and Path(pdf_path).exists():
        try:
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(pdf_path)
            page_count = len(doc)
            job_dir = settings.OUTPUT_DIR / job_id
            for i in range(page_count):
                img_path = job_dir / f"page_{i+1}.png"
                doc[i].render(scale=2.0).to_pil().save(str(img_path))
                preview_images.append(f"/api/v1/jobs/{job_id}/preview/page/{i+1}")
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f"Error generating preview images: {e}")

    ts = int(datetime.utcnow().timestamp() * 1000)
    return {
        "success": True,
        "job_id": job_id,
        "page_count": page_count,
        "pdf_url": f"/api/v1/jobs/{job_id}/download/pdf?v={ts}",
        "tex_url": f"/api/v1/jobs/{job_id}/download/tex?v={ts}",
        "preview_images": [f"{url}?v={ts}" for url in preview_images],
        "error": compile_err
    }

@app.get("/api/v1/jobs/{job_id}/preview/page/{page_idx}")
def get_preview_page(job_id: str, page_idx: int):
    job_dir = settings.OUTPUT_DIR / job_id
    img_path = job_dir / f"page_{page_idx}.png"
    if img_path.exists():
        return FileResponse(path=str(img_path), media_type="image/png")

    # If image does not exist yet, generate dynamically from PDF
    pdf_path = job_dir / "resume.pdf"
    if pdf_path.exists():
        try:
            import pypdfium2 as pdfium
            doc = pdfium.PdfDocument(str(pdf_path))
            if 1 <= page_idx <= len(doc):
                doc[page_idx - 1].render(scale=2.0).to_pil().save(str(img_path))
                return FileResponse(path=str(img_path), media_type="image/png")
        except Exception as e:
            import logging
            logging.getLogger(__name__).error(f"Error on-demand rendering preview page {page_idx}: {e}")

    raise HTTPException(status_code=404, detail="Preview page image not found")

# Mount built frontend static files if available
frontend_dist = PROJECT_ROOT / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="0.0.0.0", port=8000, reload=True)
