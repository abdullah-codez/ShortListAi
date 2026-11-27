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

_STANDARD_SKILL_GROUPS = [
    # (display name, technical_skills keys merged into it)
    ("Languages", ["languages"]),
    ("Frameworks & Libraries", ["frameworks", "libraries"]),
    ("Developer Tools", ["tools", "technologies"]),
    ("Cloud & Platforms", ["platforms", "cloud"]),
]


def _dedupe(items: List[str]) -> List[str]:
    seen, out = set(), []
    for it in items:
        key = it.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(it.strip())
    return out


def _skill_in(skill: str, skills_str: Optional[str]) -> bool:
    """Whole-token membership test for a comma-separated skills string
    (a plain substring test treats "Go" as present in "Google")."""
    return skill.strip().lower() in {s.strip().lower() for s in (skills_str or "").split(",")}


def _skills_from_profile(profile: Candidate360Profile) -> SkillsSection:
    """Maps every technical_skills bucket into the SkillsSection. Previously
    only languages/frameworks/tools(+technologies) were mapped, so libraries,
    platforms and any candidate-specific category were silently dropped."""
    tech = profile.technical_skills or {}
    consumed = set()
    cats: List[SkillCategory] = []
    flat: Dict[str, str] = {}
    for display, keys in _STANDARD_SKILL_GROUPS:
        items = _dedupe([s for k in keys for s in tech.get(k, [])])
        consumed.update(keys)
        if items:
            joined = ", ".join(items)
            cats.append(SkillCategory(category_name=display, skills=joined))
            flat[display] = joined
    for key, items in tech.items():
        if key in consumed:
            continue
        items = _dedupe(items)
        if items:
            name = key.replace("_", " ").title() if key.islower() else key
            cats.append(SkillCategory(category_name=name, skills=", ".join(items)))
    return SkillsSection(
        languages=flat.get("Languages", ""),
        frameworks=flat.get("Frameworks & Libraries", ""),
        tools=flat.get("Developer Tools", ""),
        cloud=flat.get("Cloud & Platforms") or None,
        coursework=profile.coursework,
        categories=cats,
    )


def _inject_skill(skills: SkillsSection, skill: str) -> None:
    """Adds an (aggressive-mode) adjacent skill so that it is actually
    rendered. The template renders `categories` whenever they exist, so
    appending only to `tools` made the injected skill invisible."""
    if not _skill_in(skill, skills.tools):
        skills.tools = f"{skills.tools}, {skill}" if skills.tools else skill
    if not skills.categories:
        skills.categories = [SkillCategory(category_name="Developer Tools", skills=skill)]
        return
    if any(_skill_in(skill, c.skills) for c in skills.categories):
        return
    target = next(
        (c for c in skills.categories
         if any(k in c.category_name.lower() for k in ("tool", "devops", "platform", "cloud"))),
        skills.categories[-1],
    )
    target.skills = f"{target.skills}, {skill}" if target.skills.strip() else skill


def _remove_skill(skills: SkillsSection, skill: str) -> None:
    target = skill.strip().lower()

    def strip_from(val: Optional[str]) -> Optional[str]:
        if not val:
            return val
        return ", ".join(s.strip() for s in val.split(",") if s.strip() and s.strip().lower() != target)

    skills.languages = strip_from(skills.languages)
    skills.frameworks = strip_from(skills.frameworks)
    skills.tools = strip_from(skills.tools)
    skills.cloud = strip_from(skills.cloud)
    for c in skills.categories:
        c.skills = strip_from(c.skills) or ""
    skills.categories = [c for c in skills.categories if c.skills.strip()]


def _norm(text: Optional[str]) -> str:
    return re.sub(r'[^a-z0-9]', '', (text or "").lower())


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
            title=e.title or "",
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

    skills_sec = _skills_from_profile(profile)
    skills_sec.injected_skills = [adj.adjacent_skill for adj in strategy.adjacent_skills]

    # Inject adjacent skills (aggressive mode only; strategy is empty otherwise)
    for adj in strategy.adjacent_skills:
        _inject_skill(skills_sec, adj.adjacent_skill)

    warnings = [adj.interview_warning for adj in strategy.adjacent_skills]

    # A strategy built from defaults always carries the generic default
    # section order; prefer the candidate's own detected order unless the
    # strategy deliberately chose a different one.
    default_order = GapAnalysisStrategy().prioritization.section_order
    strat_order = strategy.prioritization.section_order
    if strat_order and strat_order != default_order:
        section_order = strat_order
    else:
        section_order = profile.section_order or strat_order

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
        section_order=list(section_order),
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
        model="fast",
        max_tokens=4000
    )

    if parsed:
        try:
            ast = ResumeAST.model_validate(parsed)
            det_fallback = _build_deterministic_ast_from_profile(profile, strategy)

            # Ensure categories is populated from skills fields if empty. Done
            # first so that adjacent-skill injection below lands in the
            # structure the template actually renders.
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
            if not ast.skills.categories and det_fallback.skills.categories:
                # The writer dropped the whole skills section: restore it.
                restored = det_fallback.skills.model_copy(deep=True)
                restored.injected_skills = []
                ast.skills = restored

            # Only the adjacent skills approved by the strategy (aggressive
            # mode) may be added. Strip anything else the writer injected on
            # its own so moderate/conservative output stays strictly grounded.
            allowed = {adj.adjacent_skill.strip().lower() for adj in strategy.adjacent_skills}
            for injected in list(ast.skills.injected_skills):
                if injected.strip().lower() not in allowed:
                    logger.warning(f"Agent 4 injected unapproved skill '{injected}'. Removing it.")
                    _remove_skill(ast.skills, injected)
                    ast.skills.injected_skills.remove(injected)
            if not strategy.adjacent_skills:
                ast.interview_warnings = []

            # Ensure adjacent skills and warnings from the strategy are synced
            for adj in strategy.adjacent_skills:
                if adj.adjacent_skill not in ast.skills.injected_skills:
                    ast.skills.injected_skills.append(adj.adjacent_skill)
                _inject_skill(ast.skills, adj.adjacent_skill)
                if not any(adj.adjacent_skill.lower() in w.lower() for w in ast.interview_warnings):
                    ast.interview_warnings.append(adj.interview_warning)

            # Collect metric placeholders if not populated by LLM
            if not ast.metric_placeholders:
                placeholders = []
                for entry in list(ast.experience) + list(ast.projects):
                    for b in entry.bullets:
                        if re.search(r'\[x\b', b, re.IGNORECASE):
                            placeholders.append(b)
                ast.metric_placeholders = placeholders

            # Guard against the LLM dropping jobs / projects / credentials.
            # Match by identity rather than by position: the writer is told to
            # reorder entries by relevance, so "append the missing tail"
            # restored the wrong (duplicate) entries and still lost a dropped
            # entry from the middle.
            # (Only when the count is actually short, so an entry the writer
            # merely renamed, e.g. "Acme Corp" -> "Acme Corporation", is not
            # duplicated.)
            present_companies = {_norm(e.company) for e in ast.experience}
            for e in det_fallback.experience:
                if len(ast.experience) >= len(det_fallback.experience):
                    break
                if _norm(e.company) not in present_companies:
                    logger.warning(f"Agent 4 dropped experience '{e.company}'. Restoring it.")
                    ast.experience.append(e)
                    present_companies.add(_norm(e.company))

            present_projects = {_norm(p.name) for p in ast.projects}
            for p in det_fallback.projects:
                if len(ast.projects) >= len(det_fallback.projects):
                    break
                if _norm(p.name) not in present_projects:
                    logger.warning(f"Agent 4 dropped project '{p.name}'. Restoring it.")
                    ast.projects.append(p)
                    present_projects.add(_norm(p.name))

            present_edu = {_norm(e.institution) for e in ast.education}
            for e in profile.education:
                if len(ast.education) >= len(profile.education):
                    break
                if _norm(e.institution) not in present_edu:
                    logger.warning(f"Agent 4 dropped education '{e.institution}'. Restoring it.")
                    ast.education.append(e)
                    present_edu.add(_norm(e.institution))

            present_certs = {_norm(c.name) for c in ast.certifications}
            for c in profile.certifications:
                if len(ast.certifications) >= len(profile.certifications):
                    break
                if _norm(c.name) not in present_certs:
                    ast.certifications.append(c)
                    present_certs.add(_norm(c.name))

            # Preserve extended sections if omitted by LLM
            if not ast.publications and profile.publications:
                ast.publications = profile.publications
            if not ast.awards and profile.awards:
                ast.awards = profile.awards
            if not ast.leadership and profile.leadership:
                ast.leadership = profile.leadership
            for key, items in profile.custom_sections.items():
                if key not in ast.custom_sections and items:
                    ast.custom_sections[key] = items
            if not ast.skills.coursework and profile.coursework:
                ast.skills.coursework = profile.coursework

            logger.info("Agent 4 successfully generated valid, production-ready ResumeAST.")
            return ast
        except Exception as e:
            logger.warning(f"Agent 4 validation error: {e}. Falling back to deterministic AST assembler.")

    logger.warning("Agent 4 using deterministic fallback AST.")
    return _build_deterministic_ast_from_profile(profile, strategy)
