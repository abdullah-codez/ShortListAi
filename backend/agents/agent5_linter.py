import re
import logging
from typing import Tuple, List, Dict, Optional
from backend.schemas.resume import ResumeAST, SkillCategory
from backend.schemas.job import LintReport

logger = logging.getLogger(__name__)

# Canonical spelling dictionary (regex pattern -> replacement)
CANONICAL_SPELLINGS = [
    (r'\bC\/C\+\+(?!\w)', 'C, C++'),
    (r'\bJavaScript\/TypeScript\b', 'JavaScript, TypeScript'),
    (r'\bHTML\/CSS\b', 'HTML, CSS'),
    (r'\bReact\.js\b', 'React'),
    (r'\bGolang\b', 'Go'),
    (r'\bNodeJS\b', 'Node.js'),
    (r'\bPowerBI\b', 'Power BI'),
    (r'\bPostgreSql\b', 'PostgreSQL'),
    (r'\b3-?D\s*Printing\b', '3D Printing'),
]

# Rules that only make sense for a *standalone skill token* in the skills list
# (never for free-form bullet text: "GitHub Actions" or "github.com/foo" must
# not become "Git Actions" / "Git.com/foo").
SKILL_ONLY_CANONICAL = [
    (r'^Git[Hh]ub$', 'Git'),
]

# Month abbreviations that may carry a trailing period ("Jan." -> "Jan")
_MONTH_ABBR = r'(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)'

# Forbidden words in engineering skills
FORBIDDEN_SKILLS = [
    "vs code", "visual studio", "eclipse", "intellij", "pycharm", "vim",
    "microsoft office", "ms word", "excel", "windows", "macos",
    "leadership", "team player", "communication", "time management",
    "critical thinking", "fast learner", "hard worker", "problem solver"
]

# Banned adverbs
BANNED_ADVERBS = [
    r'\bsuccessfully\b\s*',
    r'\bdiligently\b\s*',
    r'\bexpertly\b\s*',
    r'\binnovatively\b\s*',
    r'\bmeticulously\b\s*',
    r'\bstrategically\b\s*',
]

# Banned weak verbs
BANNED_VERBS = ["utilized", "assisted", "helped", "worked on", "participated in"]

def lint_and_autofix_resume(ast: ResumeAST) -> Tuple[ResumeAST, LintReport]:
    """
    Agent 5: 100% Deterministic Rule Linter and Sanitizer.
    Validates against r/EngineeringResumes rules, auto-fixes mechanical issues,
    and returns an actionable LintReport.
    """
    report = LintReport()
    deductions = 0.0

    # 1. Contact Sanitization
    if ast.contact.phone:
        cleaned_phone = re.sub(r'^(phone|cell|mobile|tel):\s*', '', ast.contact.phone, flags=re.IGNORECASE)
        if cleaned_phone != ast.contact.phone:
            ast.contact.phone = cleaned_phone
            report.contact_violations_fixed.append("Removed 'Phone:' label prefix")
            report.auto_fixed_items.append("Cleaned phone label prefix")

    # Clean URLs
    for attr in ["github", "linkedin", "portfolio"]:
        val = getattr(ast.contact, attr)
        if val:
            cleaned_val = re.sub(r'^https?:\/\/(www\.)?', '', val).rstrip('/')
            if cleaned_val != val:
                setattr(ast.contact, attr, cleaned_val)
                report.contact_violations_fixed.append(f"Cleaned {attr} URL protocol prefix")

    # 2. Date Range Normalization
    def clean_dates(date_str: Optional[str]) -> Optional[str]:
        if not date_str:
            return date_str
        d = date_str
        d = re.sub(r'\b(current|now|ongoing)\b', 'Present', d, flags=re.IGNORECASE)
        d = re.sub(r'\b' + _MONTH_ABBR + r'\.', r'\1', d)
        # Protect numeric single dates such as "06-2022" (MM-YYYY) and
        # "2022-06" (YYYY-MM) so their hyphen is not mistaken for a range
        # separator ("06 -- 2022").
        d = re.sub(r'\b(0?[1-9]|1[0-2])-((?:19|20)\d\d)\b', '\\1\x00\\2', d)
        d = re.sub(r'\b((?:19|20)\d\d)-(0?[1-9]|1[0-2])\b(?!\d)', '\\1\x00\\2', d)
        # Normalize any sequence of hyphens/dashes to LaTeX en-dash --
        d = re.sub(r'\s*[-–—]+\s*', ' -- ', d).strip()
        return d.replace('\x00', '-')

    for job in ast.experience:
        cleaned_d = clean_dates(job.date_range)
        if cleaned_d != job.date_range:
            job.date_range = cleaned_d
            report.auto_fixed_items.append(f"Normalized date range for {job.company}")

    for edu in ast.education:
        edu.grad_date = clean_dates(edu.grad_date)

    # 3. Skills Sanitization
    def sanitize_skills_str(skills_str: str) -> Tuple[str, List[str]]:
        skills = [s.strip() for s in skills_str.split(',') if s.strip()]
        cleaned = []
        removed = []
        for s in skills:
            if s.lower() in FORBIDDEN_SKILLS:
                removed.append(s)
            else:
                # Apply canonical spelling fix
                fixed = s
                for pat, rep in CANONICAL_SPELLINGS + SKILL_ONLY_CANONICAL:
                    fixed = re.sub(pat, rep, fixed, flags=re.IGNORECASE)
                # Avoid duplicates created by normalization (e.g. "Git, GitHub")
                if fixed.lower() not in (c.lower() for c in cleaned):
                    cleaned.append(fixed)
        return ", ".join(cleaned), removed

    for field in ["languages", "frameworks", "tools"]:
        val = getattr(ast.skills, field)
        if val:
            new_val, removed = sanitize_skills_str(val)
            setattr(ast.skills, field, new_val)
            if removed:
                report.skills_violations_removed.extend(removed)
                report.auto_fixed_items.append(f"Removed non-technical / soft skills: {', '.join(removed)}")
                deductions += len(removed) * 1.5

    # Sanitize each category in categories if present
    for cat in ast.skills.categories:
        if cat.skills:
            new_val, removed = sanitize_skills_str(cat.skills)
            cat.skills = new_val
            if removed:
                report.skills_violations_removed.extend(removed)
                report.auto_fixed_items.append(f"Removed non-technical / soft skills from {cat.category_name}: {', '.join(removed)}")
                deductions += len(removed) * 1.5

    # If categories is empty, populate from sanitized fields
    if not ast.skills.categories and (ast.skills.languages or ast.skills.frameworks or ast.skills.tools or ast.skills.cloud):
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

    # 4. Bullet Points Linting & Auto-Fixing
    all_bullets: List[str] = []
    for job in ast.experience:
        all_bullets.extend(job.bullets)
    for proj in ast.projects:
        all_bullets.extend(proj.bullets)

    for i, b in enumerate(all_bullets):
        cleaned = b.strip()
        
        # Check trailing period
        if cleaned.endswith('.'):
            cleaned = cleaned.rstrip('.')
            report.trailing_periods_fixed += 1
            report.auto_fixed_items.append(f"Removed trailing period from bullet {i+1}")

        # Check pronouns. Require whitespace after the pronoun so tokens like
        # "I/O" or "My-SQL" are not misreported as pronoun violations.
        if re.search(r'^(I|We|Our|My)\s+', cleaned, re.IGNORECASE):
            cleaned = re.sub(r'^(I|We|Our|My)\s+', '', cleaned, flags=re.IGNORECASE)
            cleaned = cleaned[:1].upper() + cleaned[1:]
            report.pronoun_violations_fixed += 1
            report.auto_fixed_items.append(f"Stripped personal pronoun from bullet {i+1}")
            deductions += 2.0

        # Remove banned adverbs
        for adv_pat in BANNED_ADVERBS:
            if re.search(adv_pat, cleaned, re.IGNORECASE):
                cleaned = re.sub(adv_pat, '', cleaned, flags=re.IGNORECASE).strip()
                cleaned = cleaned[:1].upper() + cleaned[1:]
                report.auto_fixed_items.append(f"Removed fluff adverb from bullet {i+1}")

        # Canonical spellings in bullet text
        for pat, rep in CANONICAL_SPELLINGS:
            if re.search(pat, cleaned, re.IGNORECASE):
                cleaned = re.sub(pat, rep, cleaned, flags=re.IGNORECASE)
                report.canonical_spelling_fixes.append(f"Normalized spelling to '{rep}'")

        # Check weak verbs
        for weak in BANNED_VERBS:
            if re.search(r'\b' + re.escape(weak) + r'\b', cleaned, re.IGNORECASE):
                report.weak_verbs_found.append(f"Found weak/banned verb '{weak}' in: {cleaned[:40]}...")
                deductions += 3.0

        # Check orphan line wrap risk
        char_len = len(cleaned)
        rem = char_len % 95
        if 1 <= rem <= 22 and char_len > 95:
            report.orphan_line_risks.append(f"Orphan wrap risk (~{rem} chars on line 2): {cleaned[:35]}...")
            deductions += 1.0

        # Sync back cleaned bullet
        all_bullets[i] = cleaned

    # Update back into ast
    idx = 0
    for job in ast.experience:
        count = len(job.bullets)
        job.bullets = all_bullets[idx:idx+count]
        idx += count
    for proj in ast.projects:
        count = len(proj.bullets)
        proj.bullets = all_bullets[idx:idx+count]
        idx += count

    # 5. Placeholders & Final Score
    report.metric_placeholders = ast.metric_placeholders
    report.overall_score = max(50.0, round(100.0 - deductions, 1))

    return ast, report
