from typing import Optional, List, Dict, Literal
from pydantic import BaseModel, Field

class RequirementMatch(BaseModel):
    requirement_name: str = Field(..., description="Normalized requirement name from JD")
    match_type: Literal["direct_match", "semantic_match", "weak_match", "missing", "unverified"] = Field(
        ..., description="Level of evidence match"
    )
    matched_evidence: Optional[str] = Field(None, description="Summary of candidate evidence supporting this requirement")
    exact_keyword_gap: bool = Field(default=False, description="True if candidate has the underlying skill but lacks the exact keyword in resume")
    semantic_gap: bool = Field(default=False, description="True if candidate has no demonstrated conceptual experience with this requirement")

class RephrasingStrategy(BaseModel):
    original_bullet: str = Field(..., description="Original raw bullet text from Candidate 360")
    parent_entity: str = Field(..., description="Company name or project title")
    section: str = Field(default="experience", description="'experience' or 'projects'")
    relevant_jd_requirement: str = Field(..., description="JD requirement this bullet addresses")
    exact_terminology: List[str] = Field(default_factory=list, description="Exact JD keywords or terminology to incorporate")
    emphasis_aspect: str = Field(..., description="What aspect of the candidate's actual work should be highlighted")
    intended_transformation: str = Field(..., description="How to rewrite the bullet into active Google XYZ format without inventing facts")

class AdjacentSkillExpansion(BaseModel):
    """Adjacent skill recommendation for Aggressive mode only."""
    source_skill: str = Field(..., description="Skill the candidate demonstrably has (e.g., Docker, Git, Python)")
    adjacent_skill: str = Field(..., description="Adjacent technology requested by the JD (e.g., Kubernetes, CI/CD, FastAPI)")
    interview_warning: str = Field(
        ...,
        description="Explicit candidate prep note (e.g., 'Interview Prep Required: Added Kubernetes to Skills based on Docker experience. Be ready to discuss fundamentals!')"
    )

class QuantificationOpportunity(BaseModel):
    target_bullet: str = Field(..., description="Bullet point suitable for measurable result placeholder")
    parent_entity: str = Field(..., description="Company name or project title")
    metric_suggestion: str = Field(..., description="Draft bullet with [X%] or [X ms] placeholder inserted")

class ImplementationStep(BaseModel):
    target_section: str = Field(..., description="'experience', 'projects', 'skills', or 'summary'")
    target_item: str = Field(..., description="Role title, project name, or skill category")
    associated_jd_requirement: str = Field(..., description="JD requirement being targeted")
    candidate_evidence: str = Field(..., description="Verified candidate ground truth supporting this step")
    identified_gap: str = Field(..., description="Specific gap or terminology mismatch addressed")
    proposed_modification: str = Field(..., description="Actionable instruction for the Writing Agent")
    exact_keywords_to_incorporate: List[str] = Field(default_factory=list, description="Keywords to weave in")
    quantification_placeholder_required: bool = Field(default=False, description="True if an [X%] metric placeholder is needed")
    adjacent_skill_involved: bool = Field(default=False, description="True if this step involves an adjacent skill (Aggressive mode)")
    priority: Literal["high", "medium", "low"] = Field(default="medium", description="Priority level of the modification")

class ContentPrioritization(BaseModel):
    experience_order: List[str] = Field(default_factory=list, description="Prioritized list of companies/roles")
    project_order: List[str] = Field(default_factory=list, description="Prioritized list of project titles based on relevance")
    section_order: List[str] = Field(
        default_factory=lambda: ["experience", "skills", "education", "projects", "certifications"],
        description="Document section ordering"
    )

class GapAnalysisStrategy(BaseModel):
    """Actionable strategy plan produced by Agent 3 for Agent 4 to execute."""
    requirement_matches: List[RequirementMatch] = Field(default_factory=list)
    rephrasing_strategies: List[RephrasingStrategy] = Field(default_factory=list)
    adjacent_skills: List[AdjacentSkillExpansion] = Field(
        default_factory=list,
        description="Adjacent skills (populated only in Aggressive mode; empty in Moderate mode)"
    )
    quantification_opportunities: List[QuantificationOpportunity] = Field(default_factory=list)
    prioritization: ContentPrioritization = Field(default_factory=ContentPrioritization)
    implementation_plan: List[ImplementationStep] = Field(default_factory=list)
