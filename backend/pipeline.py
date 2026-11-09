import asyncio
import logging
from typing import Callable, Optional
from datetime import datetime
from pathlib import Path

from backend.config import settings
from backend.schemas.job import ResumeJob, JobStatus, LintReport
from backend.schemas.resume import StretchLevel
from backend.schemas.jd import jd_intelligence_to_analysis
from backend.db.supabase_client import db

from backend.agents.agent1_jd_intelligence import run_agent1_jd_intelligence
from backend.agents.agent2_candidate_profile import run_agent2_candidate_profile
from backend.agents.agent3_gap_analysis import run_agent3_gap_analysis
from backend.agents.agent4_resume_writer import run_agent4_resume_writer, _build_deterministic_ast_from_profile
from backend.schemas.gap_analysis import GapAnalysisStrategy

# Downstream deterministic pipeline (Preserved exactly as required)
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
    Executes the refactored 4-agent upstream pipeline + deterministic downstream compiler:
    1. Agent 1 (JD Intelligence) & Agent 2 (Candidate 360) [CONCURRENT PARALLEL EXECUTION]
    2. Agent 3 (Gap Analysis & Strategy)
    3. Agent 4 (Resume Writing - Produces complete ResumeAST)
    4. Deterministic Downstream: Agent 5 (Linter) -> Page Budget -> Tectonic LaTeX Compiler
    Total LLM API calls: Exactly 4 per successful generation.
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
        loop = asyncio.get_event_loop()

        # -------------------------------------------------------------
        # STAGE 1: Parallel Execution of Agent 1 and Agent 2
        # Model: DeepSeek-V4.1-Flash-1017 (1 call each = 2 calls)
        # -------------------------------------------------------------
        notify("analyzing_jd", 15, "Analyzing job requirements & building Candidate 360° Profile in parallel (DeepSeek-V4.1-Flash)...")
        job.status = JobStatus.analyzing_jd
        db.save_job(job)

        agent1_future = loop.run_in_executor(
            None, run_agent1_jd_intelligence, jd_text
        )
        agent2_future = loop.run_in_executor(
            None, run_agent2_candidate_profile, file_bytes, filename, candidate_context
        )

        jd_intel, candidate_profile = await asyncio.gather(agent1_future, agent2_future)

        # Store baseline extracted artifacts for UI / session reference
        job.jd_analysis = jd_intelligence_to_analysis(jd_intel)
        job.original_resume_ast = _build_deterministic_ast_from_profile(
            candidate_profile, GapAnalysisStrategy()
        )
        db.save_job(job)

        # -------------------------------------------------------------
        # STAGE 2: Agent 3 - Gap Analysis & Strategy Reasoning
        # Model: DeepSeek-V4-Pro-0813 (Exactly 1 call)
        # -------------------------------------------------------------
        notify("gap_analysis", 45, "Synthesizing gap analysis & tailoring strategy plan (DeepSeek-V4-Pro)...")
        job.status = JobStatus.gap_analysis
        db.save_job(job)

        strategy = await loop.run_in_executor(
            None, run_agent3_gap_analysis, jd_intel, candidate_profile, stretch_level
        )

        # -------------------------------------------------------------
        # STAGE 3: Agent 4 - Resume Writing
        # Model: DeepSeek-V4.1-Flash-1017 (Exactly 1 call)
        # Produces: Complete, validated ResumeAST
        # -------------------------------------------------------------
        notify("rewriting", 70, "Writing optimized resume aligned with strategy (DeepSeek-V4.1-Flash)...")
        job.status = JobStatus.rewriting
        db.save_job(job)

        ast = await loop.run_in_executor(
            None, run_agent4_resume_writer, jd_intel, candidate_profile, strategy
        )

        # -------------------------------------------------------------
        # STAGE 4: Downstream Deterministic Pipeline (100% PRESERVED)
        # 0 LLM calls - Pure on-premise verification & compilation
        # -------------------------------------------------------------

        # Agent 5: ATS & r/EngineeringResumes Rule Linter
        notify("linting", 88, "Checking ATS compliance and formatting rules...")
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

        # LaTeX Compilation & Output Generation via Tectonic
        notify("rendering", 95, "Compiling ATS-ready PDF via Tectonic...")
        job.status = JobStatus.rendering
        db.save_job(job)

        tex_path, pdf_path, compile_err = renderer.compile_pdf(job_id, ast)
        job.output_tex_path = tex_path
        job.output_pdf_path = pdf_path
        if compile_err:
            logger.info(f"Compilation note: {compile_err}")

        # High-res preview generation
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
