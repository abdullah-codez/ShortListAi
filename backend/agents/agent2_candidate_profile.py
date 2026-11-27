import logging
import json
from typing import Optional, List, Dict
from backend.schemas.candidate_360 import (
    Candidate360Profile,
    CandidateExperience,
    CandidateProject,
    SentenceDecomposition,
    SkillEvidence,
)
from backend.schemas.resume import (
    ContactInfo,
    EducationEntry,
    CertificationEntry,
    CandidateProfile
)
from backend.agents.agent1_parser import (
    extract_text_from_bytes,
    parse_resume_deterministic
)
from backend.agents.llm_client import llm_gateway

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an expert Candidate 360° Profile Intelligence Agent.
Your objective is to construct a rigorous, comprehensive 360-degree representation of the candidate grounded strictly in their actual resume text and additional user context.

Extract the information into strict JSON adhering to this schema:
{
  "contact": {
    "name": "Full Name",
    "email": "email@example.com",
    "location": "City, ST",
    "phone": "+1-555-0199",
    "github": "github.com/username",
    "linkedin": "linkedin.com/in/username",
    "portfolio": null,
    "work_auth": null,
    "clearance": null
  },
  "experience": [
    {
      "company": "Company Name",
      "title": "Software Engineer Intern",
      "location": "City, ST",
      "date_range": "Jun 2023 -- Aug 2023",
      "responsibilities": ["Developed backend services", "Maintained CI/CD pipelines"],
      "contributions": ["Architected RAG ingestion pipeline"],
      "bullets": [
        "Architected an enterprise RAG platform indexing 4,000+ documents using LangChain, PostgreSQL, and Qdrant."
      ]
    }
  ],
  "projects": [
    {
      "name": "Company Brain",
      "objectives": "Knowledge retrieval platform for internal documentation",
      "technologies": ["Python", "LangChain", "Qdrant", "PostgreSQL"],
      "implementation_details": "Implemented parent-child chunking and cross-encoder reranking",
      "contributions": ["Engineered end-to-end ingestion and vector search pipelines"],
      "achievements_and_outcomes": ["Achieved 87% retrieval accuracy"],
      "date_range": "2024",
      "url": "github.com/user/project",
      "bullets": [
        "Built end-to-end document ingestion pipeline using Qdrant and LangChain, boosting accuracy from 73% to 87%."
      ]
    }
  ],
  "technical_skills": {
    "languages": ["Python", "C++", "SQL"],
    "frameworks": ["FastAPI", "React", "PyTorch"],
    "libraries": ["LangChain", "Scikit-Learn", "SentenceTransformers"],
    "tools": ["Docker", "Git", "Kubernetes"],
    "platforms": ["AWS", "Linux"],
    "technologies": ["PostgreSQL", "Qdrant", "Redis"]
  },
  "soft_skills": {
    "leadership": ["Led technical design reviews"],
    "communication": ["Presented bi-weekly sprint demos"],
    "collaboration": ["Collaborated with product managers"],
    "problem_solving": ["Root-cause analysis for production latency"],
    "other": ["Self-directed learner"]
  },
  "education": [
    {
      "institution": "University Name",
      "location": "City, ST",
      "degree": "Bachelor of Science in Computer Science",
      "grad_date": "May 2025",
      "gpa": "3.85 / 4.00",
      "details": ["Dean's Honor List", "Relevant coursework: Operating Systems, Distributed Systems"]
    }
  ],
  "certifications": [
    {
      "name": "Supervised Machine Learning",
      "issuer": "Coursera / DeepLearning.AI",
      "date": "2024"
    }
  ],
  "achievements_and_metrics": [
    "Indexed 4,000+ enterprise documents",
    "Boosted retrieval accuracy from 73% to 87%",
    "Reduced API response latency by 35%"
  ],
  "sentence_decompositions": [
    {
      "original_sentence": "Architected an enterprise RAG platform indexing 4,000+ documents using LangChain, PostgreSQL, and Qdrant, boosting retrieval accuracy from 73% to 87%.",
      "section": "experience",
      "parent_entity": "Company Name",
      "action": "Architected",
      "object": "Enterprise RAG platform",
      "technologies": ["LangChain", "PostgreSQL", "Qdrant"],
      "purpose": "Index 4,000+ internal documents for fast retrieval",
      "domain": "Information Retrieval / RAG",
      "results_and_metrics": "Boosted retrieval accuracy from 73% to 87%"
    }
  ],
  "skill_evidence_map": [
    {
      "skill": "Qdrant",
      "associated_entity": "Company Name",
      "demonstrated_vs_mentioned": "demonstrated",
      "source": "resume"
    }
  ],
  "publications": [],
  "awards": [],
  "leadership": [],
  "custom_sections": {},
  "summary": null,
  "candidate_profile": "experienced",
  "yoe": 1,
  "page_budget": 1,
  "section_order": ["experience", "skills", "education", "projects", "certifications"]
}

CRITICAL RULES:
- candidate_profile must be one of: "student", "experienced", "career_changer"
- page_budget: 1 for 0-7 YoE, 2 for 8+ YoE
1. Sentence-level decomposition: Break EVERY single experience bullet and project bullet into (action, object, technologies, purpose, domain, results_and_metrics).
2. Skill evidence mapping: Connect every extracted skill to its proven role or project. Distinguish 'demonstrated' vs 'mentioned'.
3. Groundedness: NEVER invent skills, experiences, or metrics not present in the resume or additional context.
4. Return ONLY valid JSON.
"""


def _build_deterministic_profile(raw_text: str, candidate_context: str = "") -> Candidate360Profile:
    """Builds a zero-loss deterministic Candidate360Profile fallback."""
    det_ast = parse_resume_deterministic(raw_text, candidate_context)
    
    exp_list = []
    sentence_decomps = []
    skill_evidence = []

    for job in det_ast.experience:
        exp_list.append(CandidateExperience(
            company=job.company,
            title=job.title,
            location=job.location,
            date_range=job.date_range,
            responsibilities=[f"Worked as {job.title} at {job.company}"],
            contributions=job.bullets,
            bullets=job.bullets
        ))
        for b in job.bullets:
            sentence_decomps.append(SentenceDecomposition(
                original_sentence=b,
                section="experience",
                parent_entity=job.company,
                action=b.split()[0] if b.split() else "Engineered",
                object="Software system",
                technologies=[],
                purpose="",
                domain="Software Engineering",
                results_and_metrics=None
            ))

    proj_list = []
    for p in det_ast.projects:
        tech_list = [t.strip() for t in p.technologies.split(",") if t.strip()]
        proj_list.append(CandidateProject(
            name=p.name,
            objectives=f"Project: {p.name}",
            technologies=tech_list,
            implementation_details=None,
            contributions=p.bullets,
            achievements_and_outcomes=[],
            date_range=p.date_range,
            url=p.url,
            bullets=p.bullets
        ))
        for b in p.bullets:
            sentence_decomps.append(SentenceDecomposition(
                original_sentence=b,
                section="projects",
                parent_entity=p.name,
                action=b.split()[0] if b.split() else "Developed",
                object=p.name,
                technologies=tech_list,
                purpose="",
                domain="Software Engineering",
                results_and_metrics=None
            ))
        for t in tech_list:
            skill_evidence.append(SkillEvidence(
                skill=t,
                associated_entity=p.name,
                demonstrated_vs_mentioned="demonstrated",
                source="resume"
            ))

    def _split(val) -> List[str]:
        return [s.strip() for s in (val or "").split(",") if s.strip()]

    if det_ast.skills.categories:
        # Preserve the candidate's own skill categories verbatim (e.g.
        # "Generative AI / Agents", "Machine Learning"). Mapping only to
        # languages/frameworks/tools silently dropped every other category.
        all_tech: Dict[str, List[str]] = {}
        for cat in det_ast.skills.categories:
            name = cat.category_name.strip() or "Skills"
            all_tech.setdefault(name, []).extend(_split(cat.skills))
    else:
        all_tech = {
            "languages": _split(det_ast.skills.languages),
            "frameworks": _split(det_ast.skills.frameworks),
            "libraries": [],
            "tools": _split(det_ast.skills.tools),
            "platforms": _split(det_ast.skills.cloud),
            "technologies": []
        }

    return Candidate360Profile(
        contact=det_ast.contact,
        experience=exp_list,
        projects=proj_list,
        technical_skills=all_tech,
        soft_skills={"leadership": [], "communication": [], "collaboration": [], "problem_solving": [], "other": []},
        education=det_ast.education,
        certifications=det_ast.certifications,
        achievements_and_metrics=[],
        sentence_decompositions=sentence_decomps,
        skill_evidence_map=skill_evidence,
        publications=det_ast.publications,
        awards=det_ast.awards,
        leadership=det_ast.leadership,
        custom_sections=det_ast.custom_sections,
        summary=det_ast.summary,
        candidate_profile=det_ast.candidate_profile,
        yoe=det_ast.yoe,
        page_budget=det_ast.page_budget,
        section_order=det_ast.section_order,
        coursework=det_ast.skills.coursework,
    )


def run_agent2_candidate_profile(
    file_bytes: bytes,
    filename: str,
    candidate_context: str = ""
) -> Candidate360Profile:
    """
    Agent 2: Candidate 360° Profile Agent.
    Model: DeepSeek-V4.1-Flash-1017.
    API calls: Exactly 1 per resume generation.
    """
    logger.info("Executing Agent 2: Candidate 360° Profile Agent (DeepSeek-V4.1-Flash-1017)...")
    raw_text = extract_text_from_bytes(file_bytes, filename)
    det_profile = _build_deterministic_profile(raw_text, candidate_context)

    user_prompt = (
        f"CANDIDATE RESUME RAW TEXT:\n{raw_text}\n\n"
        f"ADDITIONAL USER CONTEXT:\n{candidate_context or 'None provided'}"
    )

    parsed = llm_gateway.complete_json(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        model="fast",
        max_tokens=4000
    )

    if parsed:
        try:
            profile = Candidate360Profile.model_validate(parsed)
            # Guard against LLM dropping jobs or projects
            if len(profile.experience) < len(det_profile.experience):
                logger.warning("Agent 2 LLM returned fewer jobs than ground truth. Preserving deterministic jobs.")
                profile.experience = det_profile.experience
            if len(profile.projects) < len(det_profile.projects):
                logger.warning("Agent 2 LLM returned fewer projects than ground truth. Preserving deterministic projects.")
                profile.projects = det_profile.projects
            if not profile.publications and det_profile.publications:
                profile.publications = det_profile.publications
            if not profile.awards and det_profile.awards:
                profile.awards = det_profile.awards
            if not profile.leadership and det_profile.leadership:
                profile.leadership = det_profile.leadership
            if not profile.custom_sections and det_profile.custom_sections:
                profile.custom_sections = det_profile.custom_sections
            # Education / certifications are credentials: never let the LLM
            # silently drop them.
            if len(profile.education) < len(det_profile.education):
                logger.warning("Agent 2 LLM returned fewer education entries than ground truth. Preserving deterministic entries.")
                profile.education = det_profile.education
            if len(profile.certifications) < len(det_profile.certifications):
                profile.certifications = det_profile.certifications
            if not profile.summary and det_profile.summary:
                profile.summary = det_profile.summary
            if not profile.coursework and det_profile.coursework:
                profile.coursework = det_profile.coursework
            if not any(profile.technical_skills.values()) and any(det_profile.technical_skills.values()):
                profile.technical_skills = det_profile.technical_skills

            logger.info(f"Agent 2 successfully constructed Candidate 360° Profile for '{profile.contact.name}'.")
            return profile
        except Exception as e:
            logger.warning(f"Agent 2 validation error: {e}. Falling back to deterministic profile.")

    logger.warning("Agent 2 using deterministic fallback.")
    return det_profile
