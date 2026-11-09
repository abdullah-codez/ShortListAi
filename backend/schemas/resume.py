from typing import Optional, List, Dict
from enum import Enum
from pydantic import BaseModel, Field

class StretchLevel(str, Enum):
    conservative = "conservative"  # Facts only, verb upgrades, strict alignment
    moderate = "moderate"          # Keyword injection + [X%] metric placeholders
    aggressive = "aggressive"      # Adjacent tech injection + interview prep warnings

class CandidateProfile(str, Enum):
    experienced = "experienced"          # 1+ full-time job, graduated
    student = "student"                  # In school / new graduate (<1 year FT)
    career_changer = "career_changer"   # Transitioning between domains

class ContactInfo(BaseModel):
    name: str = Field(..., description="Candidate full name")
    email: str = Field(..., description="Clean email address, e.g. name@gmail.com")
    location: Optional[str] = Field(None, description="City, ST (omitted for remote to prevent bias)")
    phone: Optional[str] = Field(None, description="Phone number without 'Phone:' label")
    github: Optional[str] = Field(None, description="Plain text URL, e.g. github.com/username")
    linkedin: Optional[str] = Field(None, description="Plain text URL, e.g. linkedin.com/in/username")
    portfolio: Optional[str] = Field(None, description="Personal site URL, e.g. myportfolio.com")
    work_auth: Optional[str] = Field(None, description="Work authorization, e.g. 'US Citizen'")
    clearance: Optional[str] = Field(None, description="Security clearance if applicable")

class EducationEntry(BaseModel):
    institution: str = Field(..., description="University / College name")
    location: Optional[str] = Field(None, description="City, ST (omit if in school name)")
    degree: str = Field(..., description="Full degree, e.g. 'Bachelor of Science in Computer Science'")
    grad_date: Optional[str] = Field("2024", description="Graduation date, e.g. 'May 2024' or 'Expected May 2026'")
    gpa: Optional[str] = Field(None, description="GPA if >= 3.75, e.g. '3.85 / 4.00'")
    details: List[str] = Field(default_factory=list, description="Academic honors, thesis, minor, or achievements")

class ExperienceEntry(BaseModel):
    company: str = Field(..., description="Company or organization name")
    location: Optional[str] = Field(None, description="City, ST")
    title: str = Field(..., description="Job title, e.g. 'Software Engineer'")
    date_range: str = Field(..., description="En-dash date range, e.g. 'June 2022 -- Present'")
    bullets: List[str] = Field(default_factory=list, description="List of plain text bullet points")
    relevance_score: float = Field(default=0.0, description="Relevance score to target JD (0.0 to 1.0)")
    bullet_budget: int = Field(default=3, description="Allocated bullet count to maintain 1-page fit")

class ProjectEntry(BaseModel):
    name: str = Field(..., description="Project name")
    technologies: str = Field(..., description="Comma-separated tech, e.g. 'Go, Redis, Docker'")
    date_range: Optional[str] = Field(None, description="Date or date range if applicable")
    url: Optional[str] = Field(None, description="Repo or demo link, e.g. 'github.com/user/project'")
    bullets: List[str] = Field(default_factory=list, description="Project bullet points")
    relevance_score: float = Field(default=0.0, description="Relevance score to target JD")

class CertificationEntry(BaseModel):
    name: str = Field(..., description="Certification title, e.g. 'Supervised Machine Learning'")
    issuer: Optional[str] = Field(None, description="Issuing body, e.g. 'Coursera', 'DeepLearning.AI'")
    date: Optional[str] = Field(None, description="Date or validity, e.g. '2024'")

class SkillCategory(BaseModel):
    category_name: str = Field(..., description="Category label, e.g. 'Generative AI / Agents', 'Deep Learning'")
    skills: str = Field(..., description="Comma-separated list of skills")

class SkillsSection(BaseModel):
    languages: Optional[str] = Field(default="", description="Comma-separated languages: Python, Go, C++, TypeScript")
    frameworks: Optional[str] = Field(default="", description="Comma-separated frameworks: React, FastAPI, Docker")
    tools: Optional[str] = Field(default="", description="Developer tools: Git, AWS, Kubernetes, PostgreSQL")
    cloud: Optional[str] = Field(None, description="Cloud/infra if listed separately")
    coursework: Optional[str] = Field(None, description="Relevant coursework if listed")
    categories: List[SkillCategory] = Field(default_factory=list, description="Dynamic categorized skill sets")
    injected_skills: List[str] = Field(default_factory=list, description="Skills added during Aggressive mode")

class ResumeAST(BaseModel):
    contact: ContactInfo
    education: List[EducationEntry] = Field(default_factory=list)
    experience: List[ExperienceEntry] = Field(default_factory=list)
    projects: List[ProjectEntry] = Field(default_factory=list)
    skills: SkillsSection = Field(default_factory=SkillsSection)
    certifications: List[CertificationEntry] = Field(default_factory=list)
    publications: List[str] = Field(default_factory=list, description="Published research papers and articles")
    awards: List[str] = Field(default_factory=list, description="Honors, selected achievements, and awards")
    leadership: List[str] = Field(default_factory=list, description="Leadership roles, volunteering, and extracurriculars")
    custom_sections: Dict[str, List[str]] = Field(default_factory=dict, description="Preserves any candidate-specific section without deletion")
    summary: Optional[str] = Field(None, description="Only for career changers or 10+ YoE seniors")
    candidate_profile: CandidateProfile = CandidateProfile.experienced
    yoe: int = Field(default=0, description="Total years of full-time experience")
    page_budget: int = Field(default=1, description="Target page count: 1 for <10 YoE, 2 for 10+ YoE")
    section_order: List[str] = Field(default_factory=lambda: ["experience", "skills", "education", "projects", "certifications"])
    section_titles: Dict[str, str] = Field(default_factory=dict, description="Custom display titles for sections")
    metric_placeholders: List[str] = Field(default_factory=list, description="Bullets containing [X%] markers")
    interview_warnings: List[str] = Field(default_factory=list, description="Warnings for injected tech skills")

