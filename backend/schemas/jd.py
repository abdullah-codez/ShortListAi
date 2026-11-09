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

