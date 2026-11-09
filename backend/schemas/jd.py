from typing import Optional, List
from enum import Enum
from pydantic import BaseModel, Field

class RoleLevel(str, Enum):
    junior = "junior"       # 0 - 3 YoE
    mid = "mid"             # 3 - 7 YoE
    senior = "senior"       # 7+ YoE

class JDAnalysis(BaseModel):
    role_title: str = Field(..., description="Target job title extracted from posting")
    company_name: Optional[str] = Field(None, description="Hiring company name if mentioned")
    role_level: RoleLevel = Field(default=RoleLevel.mid, description="Seniority level inferred from JD")
    required_skills: List[str] = Field(default_factory=list, description="Explicit must-have technical skills")
    preferred_skills: List[str] = Field(default_factory=list, description="Nice-to-have technical skills")
    domain_keywords: List[str] = Field(default_factory=list, description="Industry and architecture concepts")
    ats_keywords: List[str] = Field(default_factory=list, description="Priority keywords for ATS ranking")
    page_budget: int = Field(default=1, description="Recommended page length: 1 or 2")

def jd_intelligence_to_analysis(intel) -> JDAnalysis:
    """Converts a rich JDIntelligence model into backward-compatible JDAnalysis."""
    role_lvl = RoleLevel.mid
    lvl_str = (intel.job_identity.seniority_level or intel.seniority.inferred_seniority).lower()
    if any(k in lvl_str for k in ["senior", "lead", "staff", "principal"]):
        role_lvl = RoleLevel.senior
    elif any(k in lvl_str for k in ["junior", "entry", "intern", "associate"]):
        role_lvl = RoleLevel.junior

    req_skills = [
        r.normalized_name for r in intel.requirements
        if r.priority == "Mandatory" and r.type in ["Technical skill", "Domain knowledge"]
    ]
    if not req_skills:
        req_skills = intel.technical_requirements.programming_languages + intel.technical_requirements.frameworks_and_libraries

    pref_skills = [
        r.normalized_name for r in intel.requirements
        if r.priority in ["Preferred", "Optional"] and r.type in ["Technical skill", "Domain knowledge"]
    ]
    if not pref_skills:
        pref_skills = intel.technical_requirements.tools_and_platforms

    return JDAnalysis(
        role_title=intel.job_identity.job_title,
        company_name=None,
        role_level=role_lvl,
        required_skills=req_skills[:10],
        preferred_skills=pref_skills[:10],
        domain_keywords=intel.technical_requirements.domain_specific_competencies[:8],
        ats_keywords=intel.ats_keywords if intel.ats_keywords else (req_skills + pref_skills)[:15],
        page_budget=intel.page_budget
    )
