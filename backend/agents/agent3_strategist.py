import re
import logging
from typing import List, Dict, Set
from backend.schemas.resume import ResumeAST, CandidateProfile, StretchLevel
from backend.schemas.jd import JDAnalysis

logger = logging.getLogger(__name__)

# Curated adjacency mapping: (Source Technology) -> [Adjacent Technologies]
TECH_ADJACENCY = {
    "docker": ["Kubernetes", "Helm", "Docker Compose"],
    "aws": ["Terraform", "CloudFormation", "CDK"],
    "python": ["FastAPI", "Pydantic", "Celery"],
    "react": ["TypeScript", "Next.js", "Redux"],
    "postgresql": ["Redis", "Postgres", "SQL"],
    "pytorch": ["CUDA", "ONNX", "Hugging Face"],
    "git": ["GitHub Actions", "CI/CD"],
    "linux": ["Bash", "Shell Scripting"],
    "kafka": ["RabbitMQ", "Event-Driven Architecture"],
    "c++": ["C", "CMake", "GDB"]
}

def compute_overlap_score(text: str, keywords: List[str]) -> float:
    """Calculates normalized keyword presence score."""
    if not keywords:
        return 0.5
    count = 0
    lower_text = text.lower()
    for kw in keywords:
        if re.search(r'\b' + re.escape(kw.lower()) + r'\b', lower_text):
            count += 1
    return round(min(1.0, count / max(1, len(keywords) * 0.4)), 2)

def strategize_resume(ast: ResumeAST, jd: JDAnalysis, stretch_level: StretchLevel) -> ResumeAST:
    """
    Agent 3: Evaluates gaps, ranks experiences by relevance, establishes
    section hierarchy, and handles safe technology adjacency in Aggressive mode.
    """
    # 1. Score and rank experience entries
    for job in ast.experience:
        combined_text = f"{job.title} {job.company} " + " ".join(job.bullets)
        job.relevance_score = compute_overlap_score(combined_text, jd.ats_keywords)

    # 2. Score and rank projects
    for proj in ast.projects:
        combined_text = f"{proj.name} {proj.technologies} " + " ".join(proj.bullets)
        proj.relevance_score = compute_overlap_score(combined_text, jd.ats_keywords)

    # 3. Dynamic Section Ordering based on YoE & Guidelines
    if ast.yoe == 0 or ast.candidate_profile == CandidateProfile.student:
        base_order = ["education", "skills", "experience", "projects"]
    elif ast.candidate_profile == CandidateProfile.career_changer:
        base_order = ["education", "projects", "experience", "skills"]
        if not ast.summary:
            ast.summary = f"Software Engineer with engineering background transitioning into {jd.role_title}. Specializing in modern scalable systems."
    else:
        # Standard Experienced Engineer (Graduated + Working)
        base_order = ["experience", "skills", "education", "projects"]

    # Reconstruct section_order: prioritize base_order for core sections, while preserving ALL detected sections!
    final_order = [s for s in base_order if s in ast.section_order or getattr(ast, s, None)]
    for s in ast.section_order:
        if s not in final_order:
            final_order.append(s)

    # Ensure all populated extra sections are included in final_order
    for extra in ["certifications", "publications", "awards", "leadership"]:
        if getattr(ast, extra, None) and extra not in final_order:
            final_order.append(extra)
    for cust in ast.custom_sections:
        if cust not in final_order:
            final_order.append(cust)

    ast.section_order = final_order

    # 4. Allocate bullet budgets (Preserve all candidate bullets)
    if ast.experience:
        for j in ast.experience:
            j.bullet_budget = len(j.bullets)

    # 5. Technology Adjacency Injection (AGGRESSIVE MODE ONLY)
    if stretch_level == StretchLevel.aggressive:
        cat_skills_str = " ".join(f"{c.category_name} {c.skills}" for c in ast.skills.categories)
        candidate_skills_str = f"{ast.skills.languages} {ast.skills.frameworks} {ast.skills.tools} {cat_skills_str}".lower()
        candidate_bullets_str = " ".join([b for j in ast.experience for b in j.bullets]).lower()
        full_candidate_context = candidate_skills_str + " " + candidate_bullets_str

        jd_needed = set([k.lower() for k in jd.required_skills + jd.preferred_skills])
        
        injected = []
        for src_tech, adj_list in TECH_ADJACENCY.items():
            # If candidate knows src_tech
            if src_tech in full_candidate_context:
                for adj_tech in adj_list:
                    adj_lower = adj_tech.lower()
                    # If JD requires adj_tech and candidate doesn't list it yet
                    if adj_lower in jd_needed and adj_lower not in full_candidate_context:
                        injected.append((src_tech.title(), adj_tech))
        
        # Inject up to 2 adjacent technologies into tools/frameworks
        for src, adj in injected[:2]:
            if adj not in ast.skills.tools:
                if ast.skills.tools:
                    ast.skills.tools += f", {adj}"
                else:
                    ast.skills.tools = adj
                ast.skills.injected_skills.append(adj)
                ast.interview_warnings.append(
                    f"⚠️ Interview Prep Required: Added '{adj}' to Skills (based on your '{src}' experience) to match the Job Description. Be ready to discuss fundamentals in interviews!"
                )

    return ast

