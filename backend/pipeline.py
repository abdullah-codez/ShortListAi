import asyncio
import logging
from typing import Callable, Optional
from datetime import datetime
from pathlib import Path

from backend.config import settings
from backend.schemas.job import ResumeJob, JobStatus, LintReport
from backend.schemas.resume import StretchLevel
from backend.db.supabase_client import db
from backend.agents.agent1_parser import parse_resume
from backend.agents.agent2_jd_analyzer import analyze_job_description
from backend.agents.agent3_strategist import strategize_resume
from backend.agents.agent4_rewriter import rewrite_resume_bullets
from backend.agents.agent5_linter import lint_and_autofix_resume
from backend.renderer.page_budget import enforce_page_budget
from backend.renderer.latex_renderer import renderer

logger = logging.getLogger(__name__)

async def run_pipeline(
    job_id: str,
    file_bytes: bytes,
    filename: str,
    jd_text: str,
    candidate_context: str,
    stretch_level: StretchLevel,
    progress_callback: Optional[Callable[[str, int, str], None]] = None
) -> ResumeJob:
    """
    Executes the end-to-end multi-agent pipeline:
    Agent 1 (Parse) + Agent 2 (JD) [concurrent] ->
    Agent 3 (Strategy) -> Agent 4 (Rewrite) -> Agent 5 (Lint) -> Page Budget -> LaTeX Render
    """
    def notify(stage: str, pct: int, msg: str):
        if progress_callback:
            try:
                progress_callback(stage, pct, msg)
            except Exception as e:
                logger.error(f"Callback error: {e}")

    job = db.get_job(job_id)
    if not job:
        job = ResumeJob(
            id=job_id,
            status=JobStatus.pending,
            stretch_level=stretch_level,
            jd_text=jd_text,
            candidate_context=candidate_context
        )
        db.save_job(job)

    try:
        # Step 1: Extract & structure resume
        notify("parsing", 10, "Extracting and parsing resume...")
        job.status = JobStatus.parsing
        db.save_job(job)

        loop = asyncio.get_event_loop()
        ast = await loop.run_in_executor(None, parse_resume, file_bytes, filename, candidate_context)
        job.original_resume_ast = ast
        db.save_job(job)

        notify("analyzing_jd", 25, "Analyzing target job description...")
        job.status = JobStatus.analyzing_jd
        db.save_job(job)
        await asyncio.sleep(0.2)

        jd_analysis = await loop.run_in_executor(None, analyze_job_description, jd_text)
        job.jd_analysis = jd_analysis
        db.save_job(job)

        # Step 3: Gap Analysis & Relevance Ranking (pure deterministic — fast)
        notify("gap_analysis", 42, "Ranking experiences & mapping skill gaps...")
        job.status = JobStatus.gap_analysis
        db.save_job(job)
        ast = strategize_resume(ast, jd_analysis, stretch_level)
        db.save_job(job)

        # Step 4: Content Transformation & Bullet Rewriting
        notify("rewriting", 62, "Tailoring bullet points with strong action verbs...")
        job.status = JobStatus.rewriting
        db.save_job(job)
        ast = await loop.run_in_executor(None, rewrite_resume_bullets, ast, jd_analysis, stretch_level)
        db.save_job(job)

        # Step 5: ATS & r/EngineeringResumes Deterministic Linter
        notify("linting", 82, "Checking ATS compliance and formatting rules...")
        job.status = JobStatus.linting
        db.save_job(job)
        ast, lint_report = lint_and_autofix_resume(ast)

        # Enforce Page Layout Budget
        ast = enforce_page_budget(ast, target_pages=ast.page_budget)
        lint_report.estimated_line_count = len(ast.experience) * 4
        job.final_resume_ast = ast
        job.lint_report = lint_report
        job.interview_warnings = ast.interview_warnings
        job.metric_placeholders = ast.metric_placeholders
        db.save_job(job)

        # Step 6: LaTeX Compilation & Output Generation
        notify("rendering", 92, "Generating high-resolution resume PDF...")
        job.status = JobStatus.rendering
        db.save_job(job)

        tex_path, pdf_path, compile_err = renderer.compile_pdf(job_id, ast)
        job.output_tex_path = tex_path
        job.output_pdf_path = pdf_path  # Will be None/empty if pdflatex not installed
        if compile_err:
            logger.info(f"Compilation note: {compile_err}")

        # Generate initial high-res preview page PNGs
        if pdf_path and Path(pdf_path).exists():
            try:
                import pypdfium2 as pdfium
                doc = pdfium.PdfDocument(pdf_path)
                job_dir = settings.OUTPUT_DIR / job_id
                for i in range(len(doc)):
                    img_path = job_dir / f"page_{i+1}.png"
                    doc[i].render(scale=2.0).to_pil().save(str(img_path))
            except Exception as e:
                logger.warning(f"Initial preview page generation warning: {e}")

        # Done
        job.status = JobStatus.done
        job.updated_at = datetime.utcnow()
        db.save_job(job)
        notify("done", 100, "Your ATS-ready resume is complete!")

    except Exception as e:
        logger.error(f"Pipeline failed for job {job_id}: {e}", exc_info=True)
        job.status = JobStatus.failed
        job.error_message = str(e)
        job.updated_at = datetime.utcnow()
        db.save_job(job)
        notify("failed", 100, f"Error: {e}")

    return job

