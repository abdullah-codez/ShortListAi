import re
import logging
from typing import Dict, Any, List
from backend.schemas.jd import JDAnalysis, RoleLevel
from backend.agents.llm_client import llm_gateway

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """
You are an expert Job Description Semantic Analyzer.
Extract the target role requirements and keywords into strict JSON.

Output JSON Schema:
{
  "role_title": "Software Engineer",
  "company_name": "Company if mentioned",
  "role_level": "mid",  // "junior" (0-3 YoE), "mid" (3-7 YoE), or "senior" (7+ YoE)
  "required_skills": ["Python", "FastAPI", "SQL", "Docker"],
  "preferred_skills": ["Kubernetes", "AWS", "GraphQL"],
  "domain_keywords": ["Microservices", "Distributed Systems", "CI/CD"],
  "ats_keywords": ["Python", "Docker", "REST API", "PostgreSQL", "FastAPI"],
  "page_budget": 1 // 1 for junior/mid, 2 for senior
}
"""

TECH_KEYWORDS = [
    "Python", "Java", "C++", "C", "Go", "TypeScript", "JavaScript", "Rust", "SQL",
    "FastAPI", "Flask", "Django", "React", "Node.js", "Next.js", "Vue", "Angular",
    "PostgreSQL", "MySQL", "MongoDB", "Redis", "Kafka", "Elasticsearch",
    "Docker", "Kubernetes", "AWS", "GCP", "Azure", "Terraform", "CI/CD", "Git",
    "PyTorch", "TensorFlow", "Scikit-Learn", "Pandas", "NumPy", "GraphQL", "gRPC"
]

def analyze_jd_deterministic(jd_text: str) -> JDAnalysis:
    """Fallback deterministic keyword extractor if LLM is unavailable."""
    found_skills = []
    for tech in TECH_KEYWORDS:
        pattern = r'\b' + re.escape(tech) + r'\b'
        if re.search(pattern, jd_text, re.IGNORECASE):
            found_skills.append(tech)
            
    # Check seniority level
    lower_jd = jd_text.lower()
    if any(k in lower_jd for k in ["senior", "lead", "staff", "principal", "10+ years", "8+ years"]):
        role_level = RoleLevel.senior
        page_budget = 2
    elif any(k in lower_jd for k in ["junior", "entry level", "new grad", "intern", "0-2 years"]):
        role_level = RoleLevel.junior
        page_budget = 1
    else:
        role_level = RoleLevel.mid
        page_budget = 1

    first_line = jd_text.strip().splitlines()[0] if jd_text.strip() else "Software Engineer"
    role_title = first_line[:50] if len(first_line) < 50 else "Software Engineer"

    return JDAnalysis(
        role_title=role_title,
        company_name=None,
        role_level=role_level,
        required_skills=found_skills[:8],
        preferred_skills=found_skills[8:14],
        domain_keywords=["Architecture", "Scalability", "Reliability"],
        ats_keywords=found_skills,
        page_budget=page_budget
    )

def analyze_job_description(jd_text: str) -> JDAnalysis:
    """Agent 2: Analyzes job description into structured JDAnalysis."""
    user_prompt = f"JOB DESCRIPTION:\n{jd_text}"
    parsed_json = llm_gateway.complete_json(SYSTEM_PROMPT, user_prompt)
    
    if parsed_json:
        try:
            return JDAnalysis.model_validate(parsed_json)
        except Exception as e:
            logger.error(f"Failed to validate JDAnalysis: {e}")
            
    return analyze_jd_deterministic(jd_text)

