from typing import Optional, List, Dict, Literal, Any
from pydantic import BaseModel, Field, field_validator
from backend.schemas.resume import (
    ContactInfo,
    EducationEntry,
    CertificationEntry,
    CandidateProfile
)

class SentenceDecomposition(BaseModel):
    """Fine-grained semantic breakdown of a single resume sentence or bullet."""
    original_sentence: str = Field(..., description="Original raw sentence or bullet text from the resume")
    section: str = Field(default="experience", description="'experience' or 'projects'")
    parent_entity: str = Field(..., description="Company name or project title where this bullet occurred")
    action: str = Field(..., description="Core action verb performed (e.g., Developed, Architected, Engineered)")
    object: str = Field(..., description="The system, component, model, or artifact worked on")
    technologies: List[str] = Field(default_factory=list, description="Specific tools, libraries, or languages used in this sentence")
    purpose: str = Field(default="", description="The objective or business purpose of the action")
    domain: str = Field(default="", description="Technical domain (e.g., Predictive Modeling, Distributed Systems, Audio Processing)")
    results_and_metrics: Optional[str] = Field(None, description="Quantified results, metric improvements, or outcomes achieved")

class SkillEvidence(BaseModel):
    """Ground-truth mapping linking every extracted skill to its proven context."""
    skill: str = Field(..., description="Normalized skill or technology name")
    associated_entity: Optional[str] = Field(default=None, description="Role, company, or project name where the skill was applied")
    demonstrated_vs_mentioned: Literal["demonstrated", "mentioned"] = Field(
        default="demonstrated",
        description="'demonstrated' if active project/role work was done, 'mentioned' if merely listed"
    )
    source: str = Field(
        default="resume",
        description="Origin of the information: 'resume' document or 'additional_context'"
    )

class CandidateExperience(BaseModel):
    company: str = Field(..., description="Company or organization name")
    title: Optional[str] = Field(default="Software Engineer", description="Job title or role")
    location: Optional[str] = Field(None, description="Location (City, ST or Remote)")
    date_range: str = Field(..., description="Date range (e.g. 'Jun 2023 -- Aug 2023')")
    responsibilities: List[str] = Field(default_factory=list, description="Identified responsibilities")
    contributions: List[str] = Field(default_factory=list, description="Core contributions and deliverables")
    bullets: List[str] = Field(default_factory=list, description="Original bullet points")

class CandidateProject(BaseModel):
    name: str = Field(..., description="Project name")
    objectives: Optional[str] = Field(None, description="Project goals and target purpose")
    technologies: List[str] = Field(default_factory=list, description="List of technologies used")
    implementation_details: Optional[str] = Field(None, description="Architecture or implementation highlights")
    contributions: List[str] = Field(default_factory=list, description="Candidate's direct personal contributions")
    achievements_and_outcomes: List[str] = Field(default_factory=list, description="Achievements, scale, or metrics")
    date_range: Optional[str] = Field(None, description="Project date or period")
    url: Optional[str] = Field(None, description="Repository or live URL if available")
    bullets: List[str] = Field(default_factory=list, description="Original bullet points")

class Candidate360Profile(BaseModel):
    """Comprehensive 360-degree representation of the candidate across all dimensions."""
    contact: ContactInfo
    experience: List[CandidateExperience] = Field(default_factory=list)
    projects: List[CandidateProject] = Field(default_factory=list)
    technical_skills: Dict[str, List[str]] = Field(
        default_factory=lambda: {
            "languages": [],
            "frameworks": [],
            "libraries": [],
            "tools": [],
            "platforms": [],
            "technologies": []
        },
        description="Consolidated technical skills categorized by type"
    )
    soft_skills: Dict[str, List[str]] = Field(
        default_factory=lambda: {
            "leadership": [],
            "communication": [],
            "collaboration": [],
            "problem_solving": [],
            "other": []
        },
        description="Demonstrated interpersonal capabilities"
    )
    education: List[EducationEntry] = Field(default_factory=list)
    certifications: List[CertificationEntry] = Field(default_factory=list)
    achievements_and_metrics: List[str] = Field(
        default_factory=list,
        description="Catalog of verified quantifiable achievements and performance gains"
    )
    sentence_decompositions: List[SentenceDecomposition] = Field(
        default_factory=list,
        description="Sentence-level breakdown of experience and project bullet points"
    )
    skill_evidence_map: List[SkillEvidence] = Field(
        default_factory=list,
        description="Explicit evidence links connecting skills to demonstrated work"
    )
    publications: List[str] = Field(default_factory=list)
    awards: List[str] = Field(default_factory=list)
    leadership: List[str] = Field(default_factory=list)

    @field_validator("publications", "awards", "leadership", mode="before")
    @classmethod
    def _coerce_list_of_strings(cls, v: Any) -> List[str]:
        if not isinstance(v, list):
            return []
        res = []
        for item in v:
            if isinstance(item, str):
                res.append(item)
            elif isinstance(item, dict):
                parts = [str(val).strip() for val in item.values() if val]
                res.append(" -- ".join(parts))
            else:
                res.append(str(item))
        return res
    custom_sections: Dict[str, List[str]] = Field(default_factory=dict)
    summary: Optional[str] = None
    coursework: Optional[str] = Field(None, description="Relevant coursework line, if listed")
    candidate_profile: CandidateProfile = CandidateProfile.experienced
    yoe: int = Field(default=0, description="Estimated years of professional full-time experience")
    page_budget: int = Field(default=1, description="Target page budget: 1 for <10 YoE, 2 for 10+ YoE")
    section_order: List[str] = Field(
        default_factory=lambda: ["experience", "skills", "education", "projects", "certifications"]
    )
