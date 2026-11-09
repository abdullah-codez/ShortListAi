from typing import Optional, List, Literal
from pydantic import BaseModel, Field

class JobIdentity(BaseModel):
    job_title: str = Field(..., description="Target job title")
    domain: str = Field(default="Engineering", description="Industry or technical domain (e.g., Artificial Intelligence, FinTech, Distributed Systems)")
    department: Optional[str] = Field(None, description="Department or business unit if specified")
    seniority_level: str = Field(default="mid", description="junior, mid, senior, lead, staff, or executive")
    role_expectations: str = Field(default="", description="High-level narrative of overall role expectations")

class TechnicalRequirements(BaseModel):
    programming_languages: List[str] = Field(default_factory=list, description="Core programming languages required/preferred (e.g. Python, C++, Go)")
    frameworks_and_libraries: List[str] = Field(default_factory=list, description="Frameworks and libraries (e.g. PyTorch, FastAPI, React)")
    tools_and_platforms: List[str] = Field(default_factory=list, description="Developer tools and platforms (e.g. Docker, Kubernetes, AWS, Git)")
    technologies: List[str] = Field(default_factory=list, description="Specific technologies and databases (e.g. PostgreSQL, Redis, Qdrant)")
    domain_specific_competencies: List[str] = Field(default_factory=list, description="Domain knowledge areas (e.g. RAG, Microservices, LLM Evaluation)")

class SoftSkillsRequirements(BaseModel):
    communication: List[str] = Field(default_factory=list, description="Communication competencies")
    leadership: List[str] = Field(default_factory=list, description="Leadership or mentoring expectations")
    teamwork: List[str] = Field(default_factory=list, description="Collaboration and cross-functional team expectations")
    problem_solving: List[str] = Field(default_factory=list, description="Analytical and troubleshooting capabilities")
    other_interpersonal: List[str] = Field(default_factory=list, description="Other interpersonal abilities")

class JDRequirement(BaseModel):
    priority: Literal["Mandatory", "Preferred", "Optional"] = Field(default="Mandatory", description="Requirement priority level")
    type: Literal["Technical skill", "Soft skill", "Responsibility", "Experience", "Education", "Domain knowledge"] = Field(
        default="Technical skill", description="Category of requirement"
    )
    expression: Literal["Explicitly stated", "Implied"] = Field(default="Explicitly stated", description="Whether directly stated or implied")
    original_phrase: str = Field(..., description="Exact raw text/phrase from the job description")
    normalized_name: str = Field(..., description="Standardized canonical name of the requirement")

class ResponsibilityNode(BaseModel):
    core_responsibility: str = Field(..., description="High-level responsibility area")
    sub_tasks: List[str] = Field(default_factory=list, description="Specific sub-tasks or implementation activities")
    expected_outcome: Optional[str] = Field(None, description="Expected business outcome, deliverable, or result")

class SeniorityExpectations(BaseModel):
    inferred_seniority: str = Field(default="mid", description="Inferred seniority based on requirements and scope")
    ownership_level: str = Field(default="Independent contributor", description="Level of independence or autonomy expected")
    leadership_expectations: str = Field(default="Individual contributor", description="Leadership, mentoring, or architectural ownership scope")
    complexity: str = Field(default="Moderate to high complexity", description="Expected complexity of systems/problems handled")

class JDIntelligence(BaseModel):
    """Structured Job Description Intelligence representing the complete requirement tree."""
    job_identity: JobIdentity
    technical_requirements: TechnicalRequirements = Field(default_factory=TechnicalRequirements)
    soft_skills: SoftSkillsRequirements = Field(default_factory=SoftSkillsRequirements)
    requirements: List[JDRequirement] = Field(default_factory=list, description="Classified requirements list")
    responsibilities: List[ResponsibilityNode] = Field(default_factory=list, description="Hierarchical responsibilities breakdown")
    seniority: SeniorityExpectations = Field(default_factory=SeniorityExpectations)
    ats_keywords: List[str] = Field(default_factory=list, description="High-impact normalized ATS keywords for scoring and matching")
    page_budget: int = Field(default=1, description="Recommended resume page budget: 1 for junior/mid, 2 for senior (7+ YoE)")
