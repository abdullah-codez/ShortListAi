import re
import logging
from typing import List, Tuple, Dict, Any
from backend.schemas.resume import ResumeAST, StretchLevel
from backend.schemas.jd import JDAnalysis
from backend.agents.llm_client import llm_gateway

logger = logging.getLogger(__name__)

BATCH_SYSTEM_PROMPT = """
You are an expert Technical Resume Bullet Writer adhering strictly to r/EngineeringResumes standards.

RULES:
1. Output MUST be plain text JSON only. Never use LaTeX commands (no \\textbf, \\emph, etc.).
2. Follow Google's XYZ Formula: "Accomplished [X] as measured by [Y], by doing [Z]".
3. Start each bullet with a strong past-tense action verb (e.g., Architected, Engineered, Automated, Optimized, Developed).
4. Strictly banned verbs: utilized, assisted, helped, worked on, collaborated with.
5. Strictly banned adverbs: successfully, innovatively, diligently, expertly, efficiently.
6. No personal pronouns (I, we, our, my).
7. No trailing periods.
8. Length: Exactly 1 sentence, 1-2 lines. Keep concise.
9. Never fabricate factual achievements or company scope.
10. If a bullet lacks quantified metrics, insert a clear placeholder "[X%]" or "[X hrs/wk]".

JSON OUTPUT FORMAT:
{
  "bullets": [
    {
      "rewritten": "Optimized database query performance by 40% by indexing PostgreSQL tables and implementing Redis caching",
      "has_metric_placeholder": false
    }
  ]
}
"""

STRONG_VERB_MAP = {
    "worked on": "Engineered",
    "helped": "Facilitated",
    "assisted": "Contributed to",
    "utilized": "Implemented",
    "used": "Implemented",
    "coded": "Developed",
    "ran": "Orchestrated",
    "made": "Created"
}


def rewrite_bullet_deterministic(bullet: str, stretch_level: StretchLevel) -> Tuple[str, bool, str]:
    """Fallback deterministic bullet enhancer if LLM is unavailable."""
    cleaned = bullet.strip().rstrip('.')

    # Strip pronouns from beginning
    cleaned = re.sub(r'^(I|We|My|Our)\s+', '', cleaned, flags=re.IGNORECASE)

    # Replace weak verb at beginning
    has_placeholder = False
    note = ""
    for weak, strong in STRONG_VERB_MAP.items():
        pattern = r'^' + re.escape(weak) + r'\b'
        if re.search(pattern, cleaned, re.IGNORECASE):
            cleaned = re.sub(pattern, strong, cleaned, flags=re.IGNORECASE)
            break

    # Capitalize first letter
    if cleaned:
        cleaned = cleaned[0].upper() + cleaned[1:]

    # Only suggest metric placeholder if moderate/aggressive AND no metrics/numbers/percentages already exist
    if stretch_level != StretchLevel.conservative:
        has_metrics = bool(re.search(r'(\d+%?|\$\d+|\[X%\]|\[X\])', cleaned))
        if not has_metrics and not cleaned.endswith(("[X%]", "[X]")):
            cleaned += ", achieving [X%] improvement"
            has_placeholder = True
            note = "Added [X%] metric placeholder"

    return cleaned, has_placeholder, note


def rewrite_resume_bullets(ast: ResumeAST, jd: JDAnalysis, stretch_level: StretchLevel) -> ResumeAST:
    """
    Agent 4: Rewrites all experience and project bullets according to r/EngineeringResumes rules.
    Batches bullets per job/project for fast execution and minimal API calls.
    """
    jd_skills_context = ", ".join(jd.ats_keywords[:8])

    # Process Experience bullets
    for job in ast.experience:
        bullets_to_rewrite = job.bullets
        if not bullets_to_rewrite:
            continue

        bullets_text = "\n".join(f"{i+1}. {b}" for i, b in enumerate(bullets_to_rewrite))
        user_prompt = (
            f"TARGET ROLE: {jd.role_title} ({jd_skills_context})\n"
            f"STRETCH LEVEL: {stretch_level.value}\n"
            f"COMPANY: {job.company} ({job.title})\n\n"
            f"ORIGINAL BULLETS:\n{bullets_text}"
        )

        res_json = llm_gateway.complete_json(BATCH_SYSTEM_PROMPT, user_prompt)
        rewritten_list = []

        if res_json and "bullets" in res_json and isinstance(res_json["bullets"], list):
            for i, b_obj in enumerate(res_json["bullets"]):
                if isinstance(b_obj, dict) and "rewritten" in b_obj:
                    r_text = b_obj["rewritten"].strip().rstrip('.')
                    rewritten_list.append(r_text)
                    if b_obj.get("has_metric_placeholder"):
                        ast.metric_placeholders.append(r_text)
                elif isinstance(b_obj, str):
                    rewritten_list.append(b_obj.strip().rstrip('.'))

        # Fallback to deterministic rewrite for any missing bullets
        if len(rewritten_list) < len(bullets_to_rewrite):
            for bullet in bullets_to_rewrite[len(rewritten_list):]:
                r_text, has_p, _ = rewrite_bullet_deterministic(bullet, stretch_level)
                rewritten_list.append(r_text)
                if has_p:
                    ast.metric_placeholders.append(r_text)

        job.bullets = rewritten_list

    # Process Project bullets
    for proj in ast.projects:
        bullets_to_rewrite = proj.bullets
        if not bullets_to_rewrite:
            continue

        bullets_text = "\n".join(f"{i+1}. {b}" for i, b in enumerate(bullets_to_rewrite))
        user_prompt = (
            f"PROJECT: {proj.name} ({proj.technologies})\n"
            f"STRETCH LEVEL: {stretch_level.value}\n\n"
            f"ORIGINAL BULLETS:\n{bullets_text}"
        )

        res_json = llm_gateway.complete_json(BATCH_SYSTEM_PROMPT, user_prompt)
        rewritten_list = []

        if res_json and "bullets" in res_json and isinstance(res_json["bullets"], list):
            for i, b_obj in enumerate(res_json["bullets"]):
                if isinstance(b_obj, dict) and "rewritten" in b_obj:
                    r_text = b_obj["rewritten"].strip().rstrip('.')
                    rewritten_list.append(r_text)
                    if b_obj.get("has_metric_placeholder"):
                        ast.metric_placeholders.append(r_text)
                elif isinstance(b_obj, str):
                    rewritten_list.append(b_obj.strip().rstrip('.'))

        if len(rewritten_list) < len(bullets_to_rewrite):
            for bullet in bullets_to_rewrite[len(rewritten_list):]:
                r_text, has_p, _ = rewrite_bullet_deterministic(bullet, stretch_level)
                rewritten_list.append(r_text)
                if has_p:
                    ast.metric_placeholders.append(r_text)

        proj.bullets = rewritten_list

    return ast
