import logging
import json
import re
from typing import Optional, List, Dict
from backend.schemas.jd_intelligence import JDIntelligence
from backend.schemas.candidate_360 import Candidate360Profile
from backend.schemas.gap_analysis import GapAnalysisStrategy
from backend.schemas.resume import (
    ResumeAST,
    ContactInfo,
    EducationEntry,
    ExperienceEntry,
    ProjectEntry,
    SkillsSection,
    SkillCategory,
    CertificationEntry,
    CandidateProfile,
)
from backend.agents.llm_client import llm_gateway

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an elite Engineering Resume Writer (Agent 4).
Your objective is to execute the implementation plan produced by the Strategy Agent (Agent 3) and write the complete, final resume adhering strictly to the gold-standard r/EngineeringResumes principles.

CRITICAL INSTRUCTION:
Your output MUST be a single, complete, valid JSON object matching the exact ResumeAST schema below.
DO NOT wrap with extra markdown commentary. Return ONLY the valid JSON object.

Output JSON Schema:
{
  "contact": {
    "name": "Full Name",
    "email": "name@example.com",
    "location": "City, ST",
    "phone": "+1-555-0199",
    "github": "github.com/username",
    "linkedin": "linkedin.com/in/username",
    "portfolio": null,
    "work_auth": null,
    "clearance": null
  },
  "summary": null,
  "skills": {
    "languages": "Python, Go, C++, SQL, TypeScript",
    "frameworks": "FastAPI, PyTorch, LangChain, React",
    "tools": "Docker, Kubernetes, AWS, Git, PostgreSQL, Qdrant",
    "cloud": null,
    "coursework": null,
    "categories": [],
    "injected_skills": []
  },
  "experience": [
    {
      "company": "Company Name",
      "location": "City, ST",
      "title": "Software Engineer Intern",
      "date_range": "Jun 2023 -- Aug 2023",
      "bullets": [
        "Architected an enterprise RAG platform indexing 4,000+ documents using LangChain, PostgreSQL, and Qdrant, boosting retrieval accuracy from 73% to 87%",
        "Engineered asynchronous data ingestion pipelines with FastAPI and Docker, reducing ingestion latency by [X%]"
      ]
    }
  ],
  "projects": [
    {
      "name": "Company Brain",
      "technologies": "Python, LangChain, Qdrant, PostgreSQL, Docker",
      "date_range": "2024",
      "url": "github.com/username/project",
      "bullets": [
        "Built end-to-end document ingestion pipeline using Qdrant and LangChain, boosting accuracy from 73% to 87%",
        "Optimized semantic search queries with cross-encoder reranking, decreasing p95 query latency by [X ms]"
      ]
    }
  ],
  "education": [
    {
      "institution": "University Name",
      "location": "City, ST",
      "degree": "Bachelor of Science in Computer Science",
      "grad_date": "May 2025",
      "gpa": "3.85 / 4.00",
      "details": []
    }
  ],
  "certifications": [],
  "publications": [],
  "awards": [],
  "leadership": [],
  "custom_sections": {},
  "candidate_profile": "experienced",
  "yoe": 1,
  "page_budget": 1,
  "section_order": ["experience", "skills", "education", "projects", "certifications"],
  "section_titles": {},
  "metric_placeholders": [],
  "interview_warnings": []
}

SCHEMA NOTES:
- candidate_profile: "student", "experienced", or "career_changer"
- summary: only populate for 10+ YoE or career changers, otherwise null
- metric_placeholders: list of rewritten bullets that contain [X%] or [X ms]
- interview_warnings: list of interview warning strings from Strategy Agent

WRITING RULES:
1. Google XYZ Format: Write bullets as: "Accomplished [X] as measured by [Y] by doing [Z]".
2. Active Engineering Verbs: Begin every bullet with a strong past-tense action verb (e.g., Architected, Engineered, Designed, Optimized, Deployed, Accelerated). Never use weak verbs like 'worked on', 'assisted', 'helped', 'participated in'.
3. No First-Person Pronouns: Never use 'I', 'me', 'my', 'our', 'we'.
4. No Trailing Periods: Bullets must not end with a period.
5. Metric Placeholders: Where measurable metrics belong, insert non-destructive '[X%]' or '[X ms]' placeholders as specified in the strategy. Collect all bullets with placeholders into the 'metric_placeholders' array.
6. Adjacent Skills & Interview Warnings: Incorporate adjacent skills from the strategy into the skills section, record them in 'skills.injected_skills', and include their warnings in 'interview_warnings'.
7. Content Preservation: Preserve ALL candidate roles, projects, and educational credentials. Never truncate or delete sections.
8. Strictly Grounded: Never invent false employers, degrees, or unperformed projects.
"""

def _build_deterministic_ast_from_profile(
    profile: Candidate360Profile,
    strategy: GapAnalysisStrategy
) -> ResumeAST:
    """Fallback deterministic AST assembler if LLM writing is unavailable."""
    exp_entries = []
    for e in profile.experience:
        exp_entries.append(ExperienceEntry(
            company=e.company,
            location=e.location,
            title=e.title,
            date_range=e.date_range,
            bullets=[b.rstrip('.') for b in e.bullets]
        ))

    proj_entries = []
    for p in profile.projects:
        proj_entries.append(ProjectEntry(
            name=p.name,
            technologies=", ".join(p.technologies) if isinstance(p.technologies, list) else p.technologies,
            date_range=p.date_range,
            url=p.url,
            bullets=[b.rstrip('.') for b in p.bullets]
        ))

    tech = profile.technical_skills
    skills_sec = SkillsSection(
        languages=", ".join(tech.get("languages", [])),
        frameworks=", ".join(tech.get("frameworks", [])),
        tools=", ".join(tech.get("tools", []) + tech.get("technologies", [])),
        injected_skills=[adj.adjacent_skill for adj in strategy.adjacent_skills]
    )

    # Inject adjacent skills into tools if aggressive
    for adj in strategy.adjacent_skills:
        if adj.adjacent_skill not in skills_sec.tools:
            if skills_sec.tools:
                skills_sec.tools += f", {adj.adjacent_skill}"
            else:
                skills_sec.tools = adj.adjacent_skill

    # Always initialize structured categories so editor and renderer remain in perfect sync
    cats = []
    if skills_sec.languages:
        cats.append(SkillCategory(category_name="Languages", skills=skills_sec.languages))
    if skills_sec.frameworks:
        cats.append(SkillCategory(category_name="Frameworks & Libraries", skills=skills_sec.frameworks))
    if skills_sec.tools:
        cats.append(SkillCategory(category_name="Developer Tools", skills=skills_sec.tools))
    if skills_sec.cloud:
        cats.append(SkillCategory(category_name="Cloud & Infrastructure", skills=skills_sec.cloud))
    skills_sec.categories = cats

    warnings = [adj.interview_warning for adj in strategy.adjacent_skills]

    return ResumeAST(
        contact=profile.contact,
        education=profile.education,
        experience=exp_entries,
        projects=proj_entries,
        skills=skills_sec,
        certifications=profile.certifications,
        publications=profile.publications,
        awards=profile.awards,
        leadership=profile.leadership,
        custom_sections=profile.custom_sections,
        summary=profile.summary,
        candidate_profile=profile.candidate_profile,
        yoe=profile.yoe,
        page_budget=profile.page_budget,
        section_order=strategy.prioritization.section_order or profile.section_order,
        metric_placeholders=[],
        interview_warnings=warnings
    )


def run_agent4_resume_writer(
    jd: JDIntelligence,
    profile: Candidate360Profile,
    strategy: GapAnalysisStrategy
) -> ResumeAST:
    """
    Agent 4: Resume Writing Agent.
    Model: DeepSeek-V4.1-Flash-1017.
    API calls: Exactly 1 per resume generation.
    Outputs: Valid ResumeAST compatible with downstream ATS linter, page budget, and LaTeX compiler.
    """
    logger.info("Executing Agent 4: Resume Writing Agent (DeepSeek-V4.1-Flash-1017)...")

    user_prompt = (
        f"JOB DESCRIPTION INTELLIGENCE:\n{jd.model_dump_json(indent=2)}\n\n"
        f"CANDIDATE 360° PROFILE:\n{profile.model_dump_json(indent=2)}\n\n"
        f"GAP ANALYSIS & IMPLEMENTATION PLAN:\n{strategy.model_dump_json(indent=2)}"
    )

    parsed = llm_gateway.complete_json(
        system_prompt=SYSTEM_PROMPT,
        user_prompt=user_prompt,
        model="DeepSeek-V4.1-Flash-1017",
        max_tokens=4000
    )

    if parsed:
        try:
            ast = ResumeAST.model_validate(parsed)

            # Ensure adjacent skills and warnings from strategy are synced
            if strategy.adjacent_skills and not ast.interview_warnings:
                ast.interview_warnings = [adj.interview_warning for adj in strategy.adjacent_skills]
                for adj in strategy.adjacent_skills:
                    if adj.adjacent_skill not in ast.skills.injected_skills:
                        ast.skills.injected_skills.append(adj.adjacent_skill)
                    if adj.adjacent_skill not in ast.skills.tools:
                        ast.skills.tools = f"{ast.skills.tools}, {adj.adjacent_skill}".strip(", ")

            # Collect metric placeholders if not populated by LLM
            if not ast.metric_placeholders:
                placeholders = []
                for exp in ast.experience:
                    for b in exp.bullets:
                        if "[x%]" in b.lower() or "[x ms]" in b.lower() or "[x" in b.lower():
                            placeholders.append(b)
                for proj in ast.projects:
                    for b in proj.bullets:
                        if "[x%]" in b.lower() or "[x ms]" in b.lower() or "[x" in b.lower():
                            placeholders.append(b)
                ast.metric_placeholders = placeholders

            # Guard against LLM dropping jobs or projects
            if len(ast.experience) < len(profile.experience):
                logger.warning("Agent 4 wrote fewer jobs than candidate profile. Preserving all experience entries.")
                det_fallback = _build_deterministic_ast_from_profile(profile, strategy)
                for i in range(len(ast.experience), len(det_fallback.experience)):
                    ast.experience.append(det_fallback.experience[i])

            if len(ast.projects) < len(profile.projects):
                logger.warning("Agent 4 wrote fewer projects than candidate profile. Preserving all projects.")
                det_fallback = _build_deterministic_ast_from_profile(profile, strategy)
                for i in range(len(ast.projects), len(det_fallback.projects)):
                    ast.projects.append(det_fallback.projects[i])

            # Preserve extended sections if omitted by LLM
            if not ast.publications and profile.publications:
                ast.publications = profile.publications
            if not ast.awards and profile.awards:
                ast.awards = profile.awards
            if not ast.leadership and profile.leadership:
                ast.leadership = profile.leadership
            if not ast.custom_sections and profile.custom_sections:
                ast.custom_sections = profile.custom_sections

            # Ensure categories is populated from skills fields if empty
            if not ast.skills.categories:
                cats = []
                if ast.skills.languages:
                    cats.append(SkillCategory(category_name="Languages", skills=ast.skills.languages))
                if ast.skills.frameworks:
                    cats.append(SkillCategory(category_name="Frameworks & Libraries", skills=ast.skills.frameworks))
                if ast.skills.tools:
                    cats.append(SkillCategory(category_name="Developer Tools", skills=ast.skills.tools))
                if ast.skills.cloud:
                    cats.append(SkillCategory(category_name="Cloud & Infrastructure", skills=ast.skills.cloud))
                ast.skills.categories = cats

            logger.info("Agent 4 successfully generated valid, production-ready ResumeAST.")
            return ast
        except Exception as e:
            logger.warning(f"Agent 4 validation error: {e}. Falling back to deterministic AST assembler.")

    logger.warning("Agent 4 using deterministic fallback AST.")
    return _build_deterministic_ast_from_profile(profile, strategy)
