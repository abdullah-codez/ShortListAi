import math
from typing import List
from backend.schemas.resume import ResumeAST

CHARS_PER_LINE = 95 # Heuristic for 11pt Computer Modern in 7.5-inch text width

def estimate_bullet_lines(bullet: str) -> int:
    """Estimates how many physical lines a bullet will occupy."""
    length = len(bullet.strip())
    if length == 0:
        return 0
    return max(1, math.ceil(length / CHARS_PER_LINE))

def estimate_total_lines(ast: ResumeAST) -> int:
    """Calculates equivalent vertical lines for the entire document."""
    lines = 0
    # Header block: Name, contact row, optional clearance row
    lines += 4
    if ast.summary:
        lines += 2 + estimate_bullet_lines(ast.summary)

    for section in ast.section_order:
        if section == "education" and ast.education:
            lines += 2 # Section title + titlerule
            for edu in ast.education:
                lines += 2 # Institution + degree rows

        elif section == "experience" and ast.experience:
            lines += 2
            for job in ast.experience:
                lines += 2 # Company/Date + Title/Location rows
                for b in job.bullets:
                    lines += estimate_bullet_lines(b)

        elif section == "projects" and ast.projects:
            lines += 2
            for proj in ast.projects:
                lines += 1 # Project title + date
                for b in proj.bullets:
                    lines += estimate_bullet_lines(b)

        elif section == "skills":
            lines += 2
            if ast.skills.categories:
                lines += len(ast.skills.categories)
            else:
                lines += 3
                if ast.skills.cloud:
                    lines += 1

        elif section == "certifications" and ast.certifications:
            lines += 2
            lines += len(ast.certifications)

        elif section == "publications" and ast.publications:
            lines += 2
            lines += len(ast.publications)

        elif section == "awards" and ast.awards:
            lines += 2
            lines += len(ast.awards)

        elif section == "leadership" and ast.leadership:
            lines += 2
            lines += len(ast.leadership)

        elif section in ast.custom_sections and ast.custom_sections[section]:
            lines += 2
            lines += len(ast.custom_sections[section])

    return lines

def enforce_page_budget(ast: ResumeAST, target_pages: int = 1) -> ResumeAST:
    """
    Evaluates vertical space and sets page budget accordingly.
    Strictly preserves ALL bullets, jobs, projects, and sections.
    Zero deletions: never trims bullets or entries.
    If content naturally exceeds 1 page capacity, allows 2 pages (or 3 for massive CVs).
    """
    current_lines = estimate_total_lines(ast)
    if current_lines > 115:
        ast.page_budget = 3
    elif current_lines > 56:
        ast.page_budget = 2
    return ast

