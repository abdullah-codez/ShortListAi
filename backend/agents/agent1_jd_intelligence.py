import logging
import re
from typing import Optional
from backend.schemas.jd_intelligence import (
    JDIntelligence,
    JobIdentity,
    TechnicalRequirements,
    SoftSkillsRequirements,
    JDRequirement,
    ResponsibilityNode,
    SeniorityExpectations,
)
from backend.agents.llm_client import llm_gateway

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert Job Description Intelligence Agent.
Your objective is to develop a deep, comprehensive, and structured understanding of the target job description.

Extract the information into strict JSON matching this structure:
{
  "job_identity": {
    "job_title": "Senior AI / ML Engineer",
    "domain": "Artificial Intelligence / Machine Learning",
    "department": "Engineering / R&D",
    "seniority_level": "senior",
    "role_expectations": "Architect and deploy production-grade RAG and Agentic systems with low latency."
  },
  "technical_requirements": {
    "programming_languages": ["Python", "Go"],
    "frameworks_and_libraries": ["LangChain", "FastAPI", "PyTorch"],
    "tools_and_platforms": ["Docker", "Kubernetes", "AWS", "Git"],
    "technologies": ["PostgreSQL", "Qdrant", "Redis"],
    "domain_specific_competencies": ["RAG", "Agentic Workflows", "Vector Search", "LLM Evaluation"]
  },
  "soft_skills": {
    "communication": ["Cross-functional collaboration", "Technical documentation"],
    "leadership": ["Mentoring junior engineers", "Architecture design"],
    "teamwork": ["Agile sprint collaboration"],
    "problem_solving": ["Root-cause debugging", "Performance optimization"],
    "other_interpersonal": ["Ownership mindset", "Initiative"]
  },
  "requirements": [
    {
      "priority": "Mandatory",
      "type": "Technical skill",
      "expression": "Explicitly stated",
      "original_phrase": "3+ years of experience with Python and FastAPI",
      "normalized_name": "Python"
    }
  ],
  "responsibilities": [
    {
      "core_responsibility": "Develop and deploy scalable AI applications",
      "sub_tasks": [
        "Architect enterprise RAG pipelines",
        "Implement LLM safety guardrails",
        "Containerize microservices with Docker"
      ],
      "expected_outcome": "High-throughput, low-latency AI endpoints"
    }
  ],
  "seniority": {
    "inferred_seniority": "senior",
    "ownership_level": "Full system ownership and architectural design",
    "leadership_expectations": "Technical mentoring and guiding best practices",
    "complexity": "High complexity distributed systems and LLM inference pipelines"
  },
  "ats_keywords": ["Python", "FastAPI", "LangChain", "Qdrant", "Docker", "Kubernetes", "RAG", "Vector Search"],
  "page_budget": 1
}

CRITICAL RULES:
- seniority_level must be one of: "junior", "mid", "senior", "lead", "staff"
- priority must be one of: "Mandatory", "Preferred", "Optional"
- type must be one of: "Technical skill", "Soft skill", "Responsibility", "Experience", "Education", "Domain knowledge"
- expression must be one of: "Explicitly stated", "Implied"
- page_budget: 1 for junior/mid (0-7 YoE), 2 for senior (8+ YoE)
1. Preserve original JD terminology in 'original_phrase' alongside normalized terminology in 'normalized_name'.
2. Classify EVERY major requirement with priority (Mandatory, Preferred, Optional) and type.
3. Break responsibilities into a hierarchical structure with sub-tasks and expected outcomes.
4. Return ONLY valid JSON.
"""

def analyze_jd_intelligence_deterministic(jd_text: str) -> JDIntelligence:
    """Fallback deterministic JD parser if LLM is unavailable."""
    lower_jd = jd_text.lower()
    
    def has_term(term: str) -> bool:
        # Word-boundary match that also works for terms ending in symbols
        # ("C++", "CI/CD") and does not fire inside longer words
        # ("intern" in "internal", "lead" in "leadership").
        return re.search(r'(?<![\w+#])' + re.escape(term.lower()) + r'(?![\w+#])', lower_jd) is not None

    # Infer seniority
    if any(has_term(k) for k in ["senior", "lead", "staff", "principal", "10+ years", "8+ years"]):
        seniority = "senior"
        page_budget = 2
    elif any(has_term(k) for k in ["junior", "entry level", "entry-level", "new grad", "intern", "internship", "0-2 years"]):
        seniority = "junior"
        page_budget = 1
    else:
        seniority = "mid"
        page_budget = 1

    first_line = jd_text.strip().splitlines()[0] if jd_text.strip() else "Software Engineer"
    clean_title = re.sub(r'^[#* \t-]+', '', first_line)[:50]

    known_tech = [
        "Python", "Java", "C++", "Go", "TypeScript", "JavaScript", "Rust", "SQL",
        "FastAPI", "React", "PyTorch", "Docker", "Kubernetes", "AWS", "GCP", "PostgreSQL",
        "Qdrant", "Redis", "LangChain", "LangGraph", "RAG", "CI/CD", "Git"
    ]
    found_tech = [t for t in known_tech if has_term(t)]
    
    reqs = []
    for t in found_tech:
        reqs.append(JDRequirement(
            priority="Mandatory",
            type="Technical skill",
            expression="Explicitly stated",
            original_phrase=t,
            normalized_name=t
        ))

    return JDIntelligence(
        job_identity=JobIdentity(
            job_title=clean_title,
            domain="Software Engineering",
            department="Engineering",
            seniority_level=seniority,
            role_expectations=clean_title
        ),
        technical_requirements=TechnicalRequirements(
            programming_languages=[t for t in found_tech if t in ["Python", "Java", "C++", "Go", "TypeScript", "JavaScript", "Rust", "SQL"]],
            frameworks_and_libraries=[t for t in found_tech if t in ["FastAPI", "React", "PyTorch", "LangChain", "LangGraph"]],
            tools_and_platforms=[t for t in found_tech if t in ["Docker", "Kubernetes", "AWS", "GCP", "Git", "CI/CD"]],
            technologies=[t for t in found_tech if t in ["PostgreSQL", "Qdrant", "Redis"]],
            domain_specific_competencies=[t for t in found_tech if t in ["RAG"]]
        ),
        soft_skills=SoftSkillsRequirements(
            communication=["Clear technical communication"],
            leadership=["Independent technical execution"],
            teamwork=["Collaborative engineering"],
            problem_solving=["Analytical problem-solving"],
            other_interpersonal=[]
        ),
        requirements=reqs,
        responsibilities=[
            ResponsibilityNode(
                core_responsibility="Deliver core engineering features",
                sub_tasks=["Design systems", "Implement solutions", "Test and deploy"],
                expected_outcome="Production-ready features"
            )
        ],
        seniority=SeniorityExpectations(
            inferred_seniority=seniority,
            ownership_level="Standard ownership",
            leadership_expectations="Individual contributor",
            complexity="Medium to high"
        ),
        # Never invent keywords the JD does not contain.
        ats_keywords=found_tech,
        page_budget=page_budget
    )


def run_agent1_jd_intelligence(jd_text: str) -> JDIntelligence:
    """
    Agent 1: Job Description Intelligence Agent.
    Model: DeepSeek-V4.1-Flash-1017.
    API calls: Exactly 1 per resume generation.
    """
    logger.info("Executing Agent 1: Job Description Intelligence Agent (DeepSeek-V4.1-Flash-1017)...")
    user_prompt = f"TARGET JOB DESCRIPTION:\n{jd_text}"
    
    parsed = llm_gateway.complete_json(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        model="fast",
        max_tokens=4000
    )

    if parsed:
        try:
            intel = JDIntelligence.model_validate(parsed)
            logger.info(f"Agent 1 successfully extracted JD Intelligence for '{intel.job_identity.job_title}'.")
            return intel
        except Exception as e:
            logger.warning(f"Agent 1 validation error: {e}. Attempting normalized fallback.")

    logger.warning("Agent 1 using deterministic fallback.")
    return analyze_jd_intelligence_deterministic(jd_text)
