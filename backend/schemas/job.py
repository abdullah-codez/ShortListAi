from typing import Optional, List, Dict, Any
from enum import Enum
from datetime import datetime
from pydantic import BaseModel, Field
from backend.schemas.resume import ResumeAST, StretchLevel
from backend.schemas.jd import JDAnalysis

class JobStatus(str, Enum):
    pending = "pending"
    parsing = "parsing"
    analyzing_jd = "analyzing_jd"
    gap_analysis = "gap_analysis"
    rewriting = "rewriting"
    linting = "linting"
    rendering = "rendering"
    done = "done"
    failed = "failed"

class LintReport(BaseModel):
    page_budget_ok: bool = True
    estimated_line_count: int = 0
    auto_fixed_items: List[str] = Field(default_factory=list)
    weak_verbs_found: List[str] = Field(default_factory=list)
    trailing_periods_fixed: int = 0
    pronoun_violations_fixed: int = 0
    canonical_spelling_fixes: List[str] = Field(default_factory=list)
    orphan_line_risks: List[str] = Field(default_factory=list)
    metric_placeholders: List[str] = Field(default_factory=list)
    skills_violations_removed: List[str] = Field(default_factory=list)
    contact_violations_fixed: List[str] = Field(default_factory=list)
    overall_score: float = Field(default=100.0, description="ATS quality score 0-100")

class ResumeJob(BaseModel):
    id: str
    session_token: Optional[str] = Field(default=None, description="Session that owns this job; used for authorization")
    status: JobStatus = JobStatus.pending
    stretch_level: StretchLevel = StretchLevel.moderate
    jd_text: str = ""
    candidate_context: str = ""
    original_resume_ast: Optional[ResumeAST] = None
    jd_analysis: Optional[JDAnalysis] = None
    final_resume_ast: Optional[ResumeAST] = None
    lint_report: Optional[LintReport] = None
    output_pdf_path: Optional[str] = None
    output_tex_path: Optional[str] = None
    page_count: int = Field(default=1, description="Number of pages in the compiled PDF (drives the initial preview)")
    interview_warnings: List[str] = Field(default_factory=list)
    metric_placeholders: List[str] = Field(default_factory=list)
    error_message: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)

class FeedbackSubmission(BaseModel):
    session_token: str
    feedback_text: str
    rating: int = Field(default=5, ge=1, le=5)
    email: Optional[str] = None

