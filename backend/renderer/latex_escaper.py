import re
from typing import Any, List, Optional
from backend.schemas.resume import (
    ResumeAST, ContactInfo, EducationEntry, ExperienceEntry, ProjectEntry, SkillsSection,
    CertificationEntry, SkillCategory
)

# Order matters: backslash must be replaced first to avoid escaping backslashes from other escapes
ESCAPE_RULES = [
    ('\\', r'\textbackslash{}'),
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

def escape_latex_str(text: Optional[str]) -> str:
    """Escapes all LaTeX special characters in a plain text string."""
    if not text:
        return ""
    # Ensure it is a string
    res = str(text)
    for char, replacement in ESCAPE_RULES:
        res = res.replace(char, replacement)
    return res

def clean_url_str(url: Optional[str]) -> str:
    """Cleans a URL for display and href (removes https://, trailing slashes, preserves slashes, escapes LaTeX macro chars)."""
    if not url:
        return ""
    clean = url.strip()
    clean = re.sub(r'^https?:\/\/(www\.)?', '', clean)
    clean = clean.rstrip('/')
    clean = clean.replace(' ', '%20')
    clean = clean.replace('\\', '')
    clean = clean.replace('#', r'\#')
    clean = clean.replace('%', r'\%')
    return clean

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
            grad_date=escape_latex_str(edu.grad_date),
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
    escaped_custom_sections = {
        k: [escape_latex_str(item) for item in v]
        for k, v in ast.custom_sections.items()
    }
    escaped_section_titles = {
        k: escape_latex_str(v)
        for k, v in ast.section_titles.items()
    }
    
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
        section_order=ast.section_order,
        section_titles=escaped_section_titles,
        metric_placeholders=ast.metric_placeholders,
        interview_warnings=ast.interview_warnings
    )
