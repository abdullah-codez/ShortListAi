import re
from typing import Any, Dict, List, Optional
from urllib.parse import quote
from backend.schemas.resume import (
    ResumeAST, ContactInfo, EducationEntry, ExperienceEntry, ProjectEntry, SkillsSection,
    CertificationEntry, SkillCategory
)

# Escape rules for LaTeX-active characters. Backslashes are handled separately
# in escape_latex_str so the braces of \textbackslash{} are never re-escaped
# into "\{\}" (which typesets as a stray "{}" after the backslash).
ESCAPE_RULES = [
    ('&', r'\&'),
    ('%', r'\%'),
    ('$', r'\$'),
    ('#', r'\#'),
    ('_', r'\_'),
    ('{', r'\{'),
    ('}', r'\}'),
    ('~', r'\textasciitilde{}'),
    ('^', r'\textasciicircum{}'),
]

_BACKSLASH_SENTINEL = '\x00BACKSLASH\x00'


def escape_latex_str(text: Optional[str]) -> str:
    """Escapes all LaTeX special characters in a plain text string."""
    if not text:
        return ""
    # Ensure it is a string
    res = str(text)
    # Park backslashes behind a sentinel, escape everything else, then restore
    # them as \textbackslash{} so that its own braces are left intact.
    res = res.replace('\\', _BACKSLASH_SENTINEL)
    for char, replacement in ESCAPE_RULES:
        res = res.replace(char, replacement)
    return res.replace(_BACKSLASH_SENTINEL, r'\textbackslash{}')


def _strip_url(url: str) -> str:
    clean = url.strip()
    clean = re.sub(r'^https?:\/\/(www\.)?', '', clean, flags=re.IGNORECASE)
    clean = clean.rstrip('/')
    return clean.replace('\\', '')          # backslashes never belong in a URL


def clean_url_str(url: Optional[str]) -> str:
    """Cleans a URL for *display* text (removes scheme/trailing slash, keeps
    forward slashes) and escapes every LaTeX special character so a crafted
    URL cannot inject TeX. Use href_url_str() for the link target."""
    if not url:
        return ""
    clean = _strip_url(url).replace(' ', '%20')
    return escape_latex_str(clean)


def href_url_str(url: Optional[str]) -> str:
    """Builds a URL that is safe to place inside the *first* argument of
    \\href{...}. hyperref passes \\# \\% \\& \\_ through as literal characters,
    but \\textasciitilde{} etc. would end up verbatim in the link target, so the
    remaining TeX-active characters are percent-encoded instead (RFC 3986
    treats %7E and '~' as equivalent)."""
    if not url:
        return ""
    clean = _strip_url(url)
    # Percent-encode anything outside a conservative URL-safe set. '%' is kept
    # so existing escapes survive; '#', '&', '_' are kept and TeX-escaped below.
    clean = quote(clean, safe="/:@!,;=+?.-%#&_*()'")
    for ch, rep in [('%', r'\%'), ('#', r'\#'), ('&', r'\&'), ('_', r'\_')]:
        clean = clean.replace(ch, rep)
    return clean


def mailto_str(email: Optional[str]) -> str:
    """Email address suitable for \\href{mailto:...}."""
    if not email:
        return ""
    clean = quote(email.strip(), safe="@.+-_!*'%")
    for ch, rep in [('%', r'\%'), ('_', r'\_')]:
        clean = clean.replace(ch, rep)
    return clean


def sanitize_section_token(text: Optional[str]) -> str:
    """Sanitizes a section identifier/title that is emitted into \\section{...}
    (often through the Jinja `|upper` filter).

    Structural TeX characters (backslash, braces, dollar, caret, tilde) are
    DROPPED rather than escaped, because their escaped forms expand to
    letter-commands (e.g. \\textbackslash) that `|upper` would corrupt into a
    broken control sequence. The remaining name-plausible specials
    (& % # _) are escaped so they still typeset and survive `|upper`."""
    if not text:
        return ""
    s = re.sub(r'[\\{}$^~]', '', str(text))
    s = s.replace('&', r'\&').replace('%', r'\%').replace('#', r'\#').replace('_', r'\_')
    return s


def build_link_targets(ast: ResumeAST) -> Dict[str, Any]:
    """Link targets (first argument of \\href) for the template, computed from
    the *raw* AST so they are encoded for URLs rather than for display."""
    c = ast.contact
    return {
        "email": mailto_str(c.email),
        "github": href_url_str(c.github),
        "linkedin": href_url_str(c.linkedin),
        "portfolio": href_url_str(c.portfolio),
        "projects": [href_url_str(p.url) if (p.url and p.url.strip()) else "" for p in ast.projects],
    }


def escape_ast(ast: ResumeAST) -> ResumeAST:
    """
    Produces a deep-copy of ResumeAST where every text field is safely escaped
    for direct insertion into the Jinja2 LaTeX template.
    URLs are preserved with forward slashes for hyperref.
    """
    escaped_contact = ContactInfo(
        name=escape_latex_str(ast.contact.name),
        email=escape_latex_str(ast.contact.email),
        location=escape_latex_str(ast.contact.location) if ast.contact.location else None,
        phone=escape_latex_str(ast.contact.phone) if ast.contact.phone else None,
        github=clean_url_str(ast.contact.github) if ast.contact.github else None,
        linkedin=clean_url_str(ast.contact.linkedin) if ast.contact.linkedin else None,
        portfolio=clean_url_str(ast.contact.portfolio) if ast.contact.portfolio else None,
        work_auth=escape_latex_str(ast.contact.work_auth) if ast.contact.work_auth else None,
        clearance=escape_latex_str(ast.contact.clearance) if ast.contact.clearance else None,
    )

    escaped_education = []
    for edu in ast.education:
        escaped_education.append(EducationEntry(
            institution=escape_latex_str(edu.institution),
            location=escape_latex_str(edu.location) if edu.location else None,
            degree=escape_latex_str(edu.degree),
            grad_date=escape_latex_str(edu.grad_date) if edu.grad_date else None,
            gpa=escape_latex_str(edu.gpa) if edu.gpa else None,
            details=[escape_latex_str(d) for d in edu.details]
        ))

    escaped_experience = []
    for exp in ast.experience:
        escaped_bullets = [escape_latex_str(b) for b in exp.bullets]
        escaped_experience.append(ExperienceEntry(
            company=escape_latex_str(exp.company),
            location=escape_latex_str(exp.location) if exp.location else None,
            title=escape_latex_str(exp.title),
            date_range=escape_latex_str(exp.date_range),
            bullets=escaped_bullets,
            relevance_score=exp.relevance_score,
            bullet_budget=exp.bullet_budget
        ))

    escaped_projects = []
    for proj in ast.projects:
        escaped_bullets = [escape_latex_str(b) for b in proj.bullets]
        escaped_projects.append(ProjectEntry(
            name=escape_latex_str(proj.name),
            technologies=escape_latex_str(proj.technologies),
            date_range=escape_latex_str(proj.date_range) if proj.date_range else None,
            url=clean_url_str(proj.url) if (proj.url and proj.url.strip()) else None,
            bullets=escaped_bullets,
            relevance_score=proj.relevance_score
        ))

    escaped_categories = []
    for cat in ast.skills.categories:
        escaped_categories.append(SkillCategory(
            category_name=escape_latex_str(cat.category_name),
            skills=escape_latex_str(cat.skills)
        ))

    escaped_skills = SkillsSection(
        languages=escape_latex_str(ast.skills.languages),
        frameworks=escape_latex_str(ast.skills.frameworks),
        tools=escape_latex_str(ast.skills.tools),
        cloud=escape_latex_str(ast.skills.cloud) if ast.skills.cloud else None,
        coursework=escape_latex_str(ast.skills.coursework) if ast.skills.coursework else None,
        categories=escaped_categories,
        injected_skills=ast.skills.injected_skills
    )

    escaped_certifications = []
    for cert in ast.certifications:
        escaped_certifications.append(CertificationEntry(
            name=escape_latex_str(cert.name),
            issuer=escape_latex_str(cert.issuer) if cert.issuer else None,
            date=escape_latex_str(cert.date) if cert.date else None
        ))

    escaped_publications = [escape_latex_str(p) for p in ast.publications]
    escaped_awards = [escape_latex_str(a) for a in ast.awards]
    escaped_leadership = [escape_latex_str(l) for l in ast.leadership]
    # Section identifiers (keys), the order list, and title values are all
    # emitted into \section{...} (sometimes via |upper). Sanitize them with a
    # single consistent function so (a) lookups between section_order,
    # custom_sections and section_titles still line up and (b) no crafted key
    # or title can inject TeX. Plain ASCII keys like "education" are unchanged.
    escaped_custom_sections = {
        sanitize_section_token(k): [escape_latex_str(item) for item in v]
        for k, v in ast.custom_sections.items()
    }
    # Blank titles (e.g. the user cleared the title box in the editor) are
    # dropped so the template falls back to the default heading instead of
    # emitting an empty \section{}.
    escaped_section_titles = {
        sanitize_section_token(k): sanitize_section_token(v)
        for k, v in ast.section_titles.items()
        if v and sanitize_section_token(v).strip()
    }
    escaped_section_order = [sanitize_section_token(s) for s in ast.section_order]

    return ResumeAST(
        contact=escaped_contact,
        education=escaped_education,
        experience=escaped_experience,
        projects=escaped_projects,
        skills=escaped_skills,
        certifications=escaped_certifications,
        publications=escaped_publications,
        awards=escaped_awards,
        leadership=escaped_leadership,
        custom_sections=escaped_custom_sections,
        summary=escape_latex_str(ast.summary) if ast.summary else None,
        candidate_profile=ast.candidate_profile,
        yoe=ast.yoe,
        page_budget=ast.page_budget,
        section_order=escaped_section_order,
        section_titles=escaped_section_titles,
        metric_placeholders=ast.metric_placeholders,
        interview_warnings=ast.interview_warnings
    )
