import io
import re
import logging
from typing import Optional, Dict, Any, List
from datetime import datetime
import pypdf
import docx

from backend.schemas.resume import (
    ResumeAST, ContactInfo, EducationEntry, ExperienceEntry, ProjectEntry,
    SkillsSection, SkillCategory, CertificationEntry, CandidateProfile
)
from backend.agents.llm_client import llm_gateway

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """
You are an expert ATS Resume Parser.
Your ONLY task is to extract the candidate's resume information and candidate context into strict JSON.
CRITICAL RULES:
1. Extract exactly what is written. Do NOT embellish, invent, or change any factual information.
2. All bullet points must be extracted as plain text strings (NO LaTeX commands, NO html).
3. Do NOT include personal pronouns or leading bullet symbols like • or -.
4. Ensure dates are cleanly formatted (e.g. "June 2022 -- Present" or "Aug 2018 -- May 2022").
5. Preserve distinct technical skill categories (e.g. Programming, Machine Learning, Deep Learning, Generative AI / Agents, Voice AI, Backend & Tools).
6. Output MUST match the following JSON schema:
{
  "contact": {
    "name": "Full Name",
    "email": "name@example.com",
    "location": "City, ST or City, Country",
    "phone": "123-456-7890",
    "github": "github.com/username",
    "linkedin": "linkedin.com/in/username",
    "portfolio": "myportfolio.com",
    "work_auth": null,
    "clearance": null
  },
  "education": [
    {
      "institution": "University Name",
      "location": "City, ST",
      "degree": "Bachelor of Science in Computer Science",
      "grad_date": "May 2024",
      "gpa": "3.85 / 4.00"
    }
  ],
  "experience": [
    {
      "company": "Company Name",
      "location": "City, ST",
      "title": "Software Engineer",
      "date_range": "June 2022 -- Present",
      "bullets": ["Bullet 1 text", "Bullet 2 text"]
    }
  ],
  "projects": [
    {
      "name": "Project Name",
      "technologies": "Python, Docker, Redis",
      "date_range": "Jan 2023 -- May 2023",
      "url": "github.com/user/project",
      "bullets": ["Project bullet 1", "Project bullet 2"]
    }
  ],
  "skills": {
    "languages": "Python, SQL",
    "frameworks": "FastAPI, Docker",
    "tools": "Git, Linux",
    "cloud": null,
    "categories": [
      {
        "category_name": "Programming",
        "skills": "Python, SQL, C++, JavaScript"
      },
      {
        "category_name": "Generative AI / Agents",
        "skills": "RAG, LangChain, LangGraph, LLM Agents"
      }
    ]
  },
  "certifications": [
    {
      "name": "Supervised Machine Learning",
      "issuer": "Coursera",
      "date": null
    }
  ],
  "summary": null
}
"""

MONTH_NAMES = (
    r'(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|'
    r'Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)'
)
YEAR_PAT = r'(?:20\d\d|19\d\d|[’\']\d{2}\b)'
SINGLE_DATE = rf'(?:{MONTH_NAMES}\.?\s*(?:\d{{1,2}},?\s*)?|\b\d{{1,2}}[\/\.-]\s*)?{YEAR_PAT}'
PRESENT_WORDS = r'(?:Currently|Current|Present|Now|Ongoing|Till Date|To Date)'
DATE_RANGE_CORE = rf'(?:{SINGLE_DATE})\s*[-–—/]+\s*(?:{PRESENT_WORDS}|{SINGLE_DATE}|\b\d{{2}}\b)'
DATE_REGEX = rf'(?i)(?:\[\s*{DATE_RANGE_CORE}\s*\]|{DATE_RANGE_CORE})'

BULLET_REGEX = r'^[•\-\*\u2022\u2023\u25E6\u2043\u2219\u25CF\u25AA\u25A0\u25C6\u25B6\u25BA\u2218\u00B7\u2013\u2014\u2217\u25AB\u25A1\u25CA]\s*'

KNOWN_SECTIONS = {
    'summary': ['summary', 'executive summary', 'professional summary', 'objective', 'about me', 'profile', 'personal profile'],
    'skills': [
        'skills', 'technical skills', 'technical strengths', 'skills & abilities', 'technical competencies',
        'core competencies', 'technologies', 'skills & development', 'technical expertise',
        'technical proficiencies', 'tools & technologies', 'languages & technologies'
    ],
    'experience': [
        'experience', 'experiences', 'work experience', 'work experiences', 'employment history',
        'work history', 'professional experience', 'professional experiences', 'volunteering experience',
        'volunteer experience', 'relevant experience', 'career history', 'professional background',
        'research experience', 'internships', 'internship experience', 'industry experience'
    ],
    'projects': ['projects', 'personal projects', 'technical projects', 'key projects', 'academic projects', 'selected projects'],
    'education': ['education', 'academic background', 'education & training', 'academic qualifications', 'qualifications', 'educational background'],
    'certifications': ['certifications', 'licenses & certifications', 'certificates', 'accreditations', 'courses & certifications'],
    'publications': ['publications', 'selected publications', 'papers', 'research papers', 'conference proceedings', 'journal publications', 'patents', 'patents & publications'],
    'awards': ['awards', 'honors', 'honors & awards', 'awards & achievements', 'selected achievements', 'achievements', 'accolades', 'scholarships', 'awards and achievements', 'awards and honors'],
    'leadership': ['leadership', 'volunteering', 'volunteer work', 'volunteer', 'leadership & volunteering', 'leadership and volunteering', 'volunteering & leadership', 'extracurricular', 'extracurricular activities', 'leadership & interpersonal skills', 'community involvement', 'activities'],
    'coursework': ['relevant coursework', 'coursework', 'relevant courses', 'courses', 'academic coursework']
}

# Common resume headings that have no dedicated AST field. They are preserved
# verbatim as custom sections instead of being merged into the previous
# section (which silently corrupted e.g. the last experience bullet).
CUSTOM_SECTION_HEADINGS = {
    'interests', 'hobbies', 'hobbies & interests', 'interests & hobbies', 'hobbies and interests',
    'languages spoken', 'spoken languages', 'additional information', 'references',
    'research', 'research interests', 'talks', 'speaking', 'presentations', 'conferences',
    'memberships', 'professional memberships', 'affiliations', 'professional affiliations',
    'open source', 'open source contributions', 'teaching', 'teaching experience',
    'military service', 'training', 'workshops',
}

DEGREE_KEYWORDS = r'\b(Bachelor\s+of|Master\s+of|Masters\s+in|Bachelors\s+in|PhD|Doctor\s+of|B\.?S\.?|M\.?S\.?|B\.?Tech|B\.?E\.?|B\.?A\.?|M\.?A\.?|Associate\s+of|Diploma\s+in|Undergraduate|Graduate)\b'
INSTITUTION_KEYWORDS = r'\b(University|College|Institute|School|Academy|Polytechnic|PIEAS|Sciences|Faculty|EPFL|IIT|ITB)\b'


# Short standalone words that legitimately follow a single capital letter
# ("Plan B for growth", "Vitamin C and", "Type T is") and must never be glued.
_LIGATURE_STOPWORDS = {
    'a', 'an', 'and', 'are', 'as', 'at', 'be', 'by', 'for', 'from', 'has', 'in',
    'into', 'is', 'it', 'of', 'on', 'or', 'over', 'the', 'to', 'via', 'was',
    'were', 'with', 'vs', 'plus', 'then', 'than', 'that', 'this', 'using',
}


def fix_broken_ligatures(text: str) -> str:
    """Repairs words broken by PDF font kerning (e.g. 'V oice' -> 'Voice', 'T ools' -> 'Tools').

    Kerning splits happen after capitals with large overhangs (T, V, W, Y, P, F, L)
    and the continuation is always lowercase. Restricting to those letters, to a
    lowercase continuation, and skipping common stop-words avoids corrupting real
    text such as "C Python", "John F Kennedy", "R programming" or "Plan B for".
    """
    def _join(m: re.Match) -> str:
        if m.group(2).lower() in _LIGATURE_STOPWORDS:
            return m.group(0)
        return m.group(1) + m.group(2)

    return re.sub(r'(?<![\w.])([FLPTVWY]) ([a-z]{2,})\b', _join, text)


def clean_header_line(line: str) -> str:
    """Strips decorative punctuation (underscores, dashes, colons, markers) from section headers."""
    l = re.sub(r'[\s_—–\-=~\*#:]+$', '', line.strip())
    l = re.sub(r'^(?:#+\s*|\d+[\.\)]\s*)', '', l).strip()
    return l


def extract_text_from_bytes(file_bytes: bytes, filename: str) -> str:
    """Extracts raw text prioritizing pypdfium2 (Chrome PDFium engine) for high fidelity line flow."""
    ext = filename.lower().split('.')[-1]
    text = ""
    try:
        if ext == "pdf":
            try:
                import pypdfium2 as pdfium
                doc = pdfium.PdfDocument(file_bytes)
                for page in doc:
                    textpage = page.get_textpage()
                    t = textpage.get_text_range()
                    if t and t.strip():
                        text += t + "\n"
            except Exception as e_pdfium:
                logger.warning(f"pypdfium2 extraction failed, using pypdf fallback: {e_pdfium}")
                reader = pypdf.PdfReader(io.BytesIO(file_bytes))
                for page in reader.pages:
                    extracted = page.extract_text()
                    if extracted:
                        text += extracted + "\n"
        elif ext in ["docx", "doc"]:
            doc = docx.Document(io.BytesIO(file_bytes))
            for p in doc.paragraphs:
                if p.text.strip():
                    text += p.text + "\n"
        else:
            text = file_bytes.decode("utf-8", errors="ignore")
    except Exception as e:
        logger.error(f"Failed to extract text from {filename}: {e}")
        text = file_bytes.decode("utf-8", errors="ignore")

    # Clean known icon tokens and weird font glyphs
    cleaned = text
    cleaned = re.sub(r'/(?:external-link-alt|ci[^\w\s]*y?|gl[^\w\s]*be|phone[^\w\s]*)', ' ', cleaned)
    cleaned = re.sub(r'[♂✉€ï§½\x80\x83]', ' ', cleaned)
    # De-hyphenate broken words across linebreaks
    cleaned = re.sub(r'(\w+)-\n(\w+)', r'\1\2', cleaned)
    # Repair font kerning splits
    cleaned = fix_broken_ligatures(cleaned)
    return cleaned.strip()


def split_sections(text: str) -> tuple[Dict[str, List[str]], List[str], List[str]]:
    """Partitions text into section dictionaries using flexible header boundary recognition."""
    lines = text.splitlines()
    section_bounds = []

    for idx, raw_l in enumerate(lines):
        cl = clean_header_line(raw_l).lower()
        cl_norm = cl.replace('&', 'and')
        matched_sec = None
        for sec_key, syns in KNOWN_SECTIONS.items():
            if cl in syns or cl_norm in [s.replace('&', 'and') for s in syns]:
                matched_sec = sec_key
                break
        if not matched_sec and (cl in CUSTOM_SECTION_HEADINGS or cl_norm in {h.replace('&', 'and') for h in CUSTOM_SECTION_HEADINGS}):
            # Custom section key = the heading as written (title-cased), so the
            # renderer's default title reads naturally.
            matched_sec = clean_header_line(raw_l).strip().title()
        if matched_sec:
            section_bounds.append((idx, matched_sec, raw_l.strip()))

    sections: Dict[str, List[str]] = {}
    detected_order: List[str] = []
    for i, (start_idx, sec_key, _) in enumerate(section_bounds):
        end_idx = section_bounds[i + 1][0] if i + 1 < len(section_bounds) else len(lines)
        sec_lines = lines[start_idx + 1:end_idx]
        if sec_key in sections:
            sections[sec_key].extend(sec_lines)
        else:
            sections[sec_key] = sec_lines
            detected_order.append(sec_key)

    header_lines = lines[:section_bounds[0][0]] if section_bounds else lines[:8]
    return sections, header_lines, detected_order


_MONTH_INDEX = {
    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
    'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12,
}
_YOE_DATE_TOKEN = re.compile(
    r'(?:(?P<mon>jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s*(?:\d{1,2},?\s*)?'
    r'|(?P<num>\b(?:0?[1-9]|1[0-2]))\s*[/.\-]\s*)?'
    r'(?P<year>\b(?:19|20)\d\d\b)',
    re.IGNORECASE,
)


def _job_interval(date_range: str) -> Optional[tuple]:
    """Parses a date range into an inclusive (start, end) month index, or None."""
    dates = (date_range or "").lower()
    tokens = []
    for m in _YOE_DATE_TOKEN.finditer(dates):
        month = None
        if m.group('mon'):
            month = _MONTH_INDEX[m.group('mon')[:3].lower()]
        elif m.group('num'):
            month = int(m.group('num'))
        tokens.append((int(m.group('year')), month))
    if not tokens:
        return None

    now = datetime.now()
    is_present = any(pw in dates for pw in ["present", "current", "now", "ongoing", "till date", "to date"])

    start_y, start_m = tokens[0]
    start = start_y * 12 + ((start_m or 1) - 1)
    if len(tokens) >= 2:
        end_y, end_m = tokens[1]
        # Year-only end date: assume the role ran through that year's end
        end = end_y * 12 + ((end_m or 12) - 1)
    elif is_present:
        end = now.year * 12 + (now.month - 1)
    else:
        # Single date: a role that started and ended in that month / year
        end = start if start_m else start_y * 12 + 11
    if end < start:
        return None
    return (start, end)


def calculate_yoe(experience: List[ExperienceEntry]) -> int:
    """Computes total years of experience from date strings.

    Uses month precision when months are given (a 3-month internship is
    3 months, not a full year) and merges overlapping roles so concurrent
    jobs are not double-counted. Unparseable date ranges contribute nothing
    rather than an invented year.
    """
    intervals = sorted(iv for iv in (_job_interval(j.date_range) for j in experience) if iv)
    total_months = 0
    cur_start = cur_end = None
    for start, end in intervals:
        if cur_end is None or start > cur_end + 1:
            if cur_end is not None:
                total_months += cur_end - cur_start + 1
            cur_start, cur_end = start, end
        else:
            cur_end = max(cur_end, end)
    if cur_end is not None:
        total_months += cur_end - cur_start + 1

    return max(0, total_months // 12)


def _extract_contact_info(top_lines: List[str], full_text: str) -> ContactInfo:
    """Robust extraction of candidate contact header."""
    email_m = re.search(r'[\w\.\+-]+@[\w\.-]+\.\w+', full_text)
    # Never invent a contact address; leave blank when none is present.
    email = email_m.group(0) if email_m else ""

    phone_m = re.search(r'(\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4,8}', full_text)
    phone = phone_m.group(0).strip() if phone_m else None

    # Name is first clean candidate line
    name = "Candidate"
    for l in top_lines[:4]:
        clean = l.strip()
        if (
            '@' not in clean
            and not re.match(r'^[\+\d\s\(\)\-]+$', clean)
            and not clean.startswith('http')
            and len(clean) < 60
            and len(clean.split()) <= 5
            and 'resume' not in clean.lower()
            and 'curriculum' not in clean.lower()
        ):
            name = clean
            break

    # If first line wasn't picked, take very first non-empty line
    if name == "Candidate" and top_lines:
        first = top_lines[0].strip()
        if '@' not in first and not first.startswith('http'):
            name = first

    # Location: Scoped to header block
    location = None
    loc_pat = r'\b([A-Z][a-zA-Z\s]{1,25},\s*(?:[A-Z]{2,4}|[A-Z][a-zA-Z\s]{1,25}))'
    for l in top_lines:
        parts = re.split(r'[-—–\|]', l)
        for p in parts:
            p_clean = p.strip()
            if '@' not in p_clean and 'http' not in p_clean and 'linkedin' not in p_clean and 'github' not in p_clean:
                m = re.search(loc_pat, p_clean)
                if m:
                    location = m.group(1).strip()
                    break
        if location:
            break

    github_m = re.search(r'github\.com/[\w\-]+', full_text, re.IGNORECASE)
    linkedin_m = re.search(r'linkedin\.com/in/[\w\-]+', full_text, re.IGNORECASE)
    # Portfolio: only look in the header block, never take the domain of an
    # email address (jane@hotmail.com -> "hotmail.com"), and skip well-known
    # non-portfolio hosts.
    portfolio = None
    excluded_hosts = ('github', 'linkedin', 'gmail', 'hotmail', 'outlook', 'yahoo',
                      'icloud', 'proton', 'live.com', 'aol.com', 'mail.')
    header_text = "\n".join(top_lines)
    for port_m in re.finditer(
        r'(?<![@\w.\-])(?:https?:\/\/)?((?:[a-zA-Z0-9\-]+\.)+(?:dev|io|me|com|org|net|ai|app|tech|site)\b(?:/[\w\-./~%]*)?)',
        header_text,
    ):
        cand = port_m.group(1).rstrip('/.')
        if not any(h in cand.lower() for h in excluded_hosts):
            portfolio = cand
            break

    return ContactInfo(
        name=name,
        email=email,
        phone=phone,
        location=location,
        github=github_m.group(0) if github_m else None,
        linkedin=linkedin_m.group(0) if linkedin_m else None,
        portfolio=portfolio,
    )


def _extract_education_deterministic(lines: List[str]) -> List[EducationEntry]:
    """Universal education parser extracting institutions, degrees, dates, and academic details/honors."""
    clean_lines = [
        l.strip() for l in lines
        if l.strip() and not any(cl in clean_header_line(l).lower() for cl in KNOWN_SECTIONS['education'])
    ]
    if not clean_lines:
        # Do NOT fabricate a degree/institution the candidate never listed.
        return []

    entries: List[EducationEntry] = []
    curr_entry: Optional[EducationEntry] = None

    for line in clean_lines:
        date_m = re.search(DATE_REGEX, line)
        if not date_m:
            date_m = re.search(r'\b(20\d\d|19\d\d)\b', line)

        is_detail_word = any(w in line.lower() for w in ['thesis', 'advised', 'medalist', 'minor', 'cum laude', 'honors', 'dean'])
        is_deg = bool(re.search(DEGREE_KEYWORDS, line, re.IGNORECASE)) and not is_detail_word
        is_inst = bool(re.search(INSTITUTION_KEYWORDS, line, re.IGNORECASE)) and not is_detail_word
        has_date = bool(date_m) and not is_detail_word

        is_new_edu = (has_date and (is_deg or is_inst)) or (is_deg and is_inst) or (has_date and not entries)

        if is_new_edu:
            clean_l = line
            if date_m:
                clean_l = clean_l[:date_m.start()] + ' ' + clean_l[date_m.end():]

            gpa_m = re.search(r'(?:CGPA|GPA|(?:\d+\.\d+/\d+\.\d+))[:\s]*([\d\.\s/]+)?', clean_l, re.IGNORECASE)
            gpa = None
            if gpa_m:
                gpa = gpa_m.group(0).strip().rstrip('.')
                clean_l = clean_l[:gpa_m.start()] + ' ' + clean_l[gpa_m.end():]

            clean_l = re.sub(r'[\s_—–\-=~\*#:,]+$', '', clean_l).strip()

            # Only record what is actually written; never substitute a
            # placeholder institution, degree or graduation year.
            inst = ""
            deg = ""

            parts = [p.strip() for p in clean_l.split(',') if p.strip()]
            for p in parts:
                if re.search(INSTITUTION_KEYWORDS, p, re.IGNORECASE) and not re.search(DEGREE_KEYWORDS, p, re.IGNORECASE):
                    inst = p
                elif re.search(DEGREE_KEYWORDS, p, re.IGNORECASE):
                    deg = p
                elif not inst:
                    inst = p

            curr_entry = EducationEntry(
                institution=inst[:80],
                degree=deg[:100],
                grad_date=date_m.group(0).strip() if date_m else None,
                gpa=gpa,
                details=[]
            )
            entries.append(curr_entry)
        else:
            if curr_entry:
                curr_entry.details.append(line)
            elif entries:
                entries[-1].details.append(line)

    # Return only what was actually parsed; never invent a placeholder degree.
    return entries


TITLE_KEYWORDS_STRONG = r'\b(Engineer|Developer|Scientist|Intern|Specialist|Lead|Tech\s+Lead|Manager|Analyst|Assistant|Architect|Consultant|Director|Officer|Mentor|Founder|Co-Founder|CTO|CEO|VP|Head\s+of)\b'
TITLE_KEYWORDS = r'(?:Engineer|Developer|Scientist|Intern|Specialist|Lead|Manager|Analyst|Assistant|Architect|Consultant|Director|Officer|Mentor|Founder|CTO|CEO|VP|Head)'
TITLE_WORDS_LIST = ["engineer", "developer", "scientist", "intern", "specialist", "lead", "manager", "analyst", "assistant", "architect", "consultant", "director", "mentor", "founder", "cto", "ceo"]
US_STATES = r'(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)'
KNOWN_COUNTRIES = r'(?:United States|USA|UK|Pakistan|India|Egypt|Canada|Germany|France|China|Australia|Thailand|Singapore|Indonesia|Switzerland|Remote)'
KNOWN_CITIES = r'(?:New York|San Antonio|San Francisco|San Diego|San Jose|Los Angeles|Las Vegas|Bangalore|Bengaluru|Chennai|Islamabad|Singapore|Jakarta|Bangkok|[A-Z][a-z]+)'
LOC_REGEX = rf'\b({KNOWN_CITIES},\s*(?:{US_STATES}|{KNOWN_COUNTRIES}))(?:\s*\(Remote\))?'

def _is_bullet_line(line: str) -> bool:
    if bool(re.match(BULLET_REGEX, line)):
        return True
    if re.match(r'^Description[:\s]+', line, re.IGNORECASE):
        return True
    return False

def _extract_experience_deterministic(lines: List[str]) -> List[ExperienceEntry]:
    """Universal work experience parser extracting companies, roles, dates, and bullets."""
    clean_lines = [
        l.strip() for l in lines
        if l.strip() and not any(cl in clean_header_line(l).lower() for cl in KNOWN_SECTIONS['experience'])
    ]
    if not clean_lines:
        return []

    jobs: List[ExperienceEntry] = []
    current_job: Optional[Dict[str, Any]] = None

    i = 0
    while i < len(clean_lines):
        line = clean_lines[i]
        is_bullet = _is_bullet_line(line)
        clean_l = re.sub(BULLET_REGEX, '', line).strip()
        clean_l = re.sub(r'^(?:Description|Title)[:\s]+', '', clean_l, flags=re.IGNORECASE).strip()

        direct_date_m = re.search(DATE_REGEX, line)
        date_m = direct_date_m
        date_offset = 0

        if not direct_date_m and not is_bullet:
            for offset in range(1, min(5, len(clean_lines) - i)):
                cand_l = clean_lines[i + offset]
                if _is_bullet_line(cand_l):
                    break
                m = re.search(DATE_REGEX, cand_l)
                if m:
                    date_m = m
                    date_offset = offset
                    break

        if current_job and current_job['bullets']:
            has_title_kw = bool(re.search(TITLE_KEYWORDS_STRONG, line, re.IGNORECASE)) or line.lower().startswith('title')
            is_new_job_start = not is_bullet and ((direct_date_m is not None) or (has_title_kw and date_m is not None))
        else:
            is_new_job_start = not is_bullet and (date_m is not None)

        if is_new_job_start and clean_l and clean_l[0].islower():
            is_new_job_start = False

        if is_new_job_start:
            if current_job and (current_job['bullets'] or current_job['headers']):
                jobs.append(_build_experience_entry(current_job))
            current_job = {'headers': [], 'bullets': [], 'date': ''}

            block_end = i + date_offset + 1
            for j in range(i, block_end):
                hl = clean_lines[j]
                hl_clean = re.sub(BULLET_REGEX, '', hl).strip()
                hl_clean = re.sub(r'^(?:Title|Description)[:\s]+', '', hl_clean, flags=re.IGNORECASE).strip()
                dm = re.search(DATE_REGEX, hl_clean)
                if dm:
                    current_job['date'] = dm.group(0).strip().strip('[]')
                    rest = (hl_clean[:dm.start()] + ' ' + hl_clean[dm.end():]).strip()
                    if rest:
                        current_job['headers'].append(rest)
                else:
                    current_job['headers'].append(hl_clean)
            i = block_end
            continue
        elif is_bullet:
            if not current_job:
                current_job = {'headers': [], 'bullets': [], 'date': ''}
            if clean_l:
                current_job['bullets'].append(clean_l)
        else:
            if current_job and current_job['bullets']:
                prev = current_job['bullets'][-1]
                if prev.endswith('-') or prev.endswith('\ufffe'):
                    current_job['bullets'][-1] = prev.rstrip('-\ufffe') + clean_l
                else:
                    current_job['bullets'][-1] = prev + ' ' + clean_l
            elif current_job:
                current_job['headers'].append(clean_l)
            else:
                current_job = {'headers': [clean_l], 'bullets': [], 'date': ''}
        i += 1

    if current_job and (current_job['bullets'] or current_job['headers']):
        jobs.append(_build_experience_entry(current_job))

    return jobs


def _build_experience_entry(job_dict: Dict[str, Any]) -> ExperienceEntry:
    headers = job_dict.get("headers", [])
    bullets = job_dict.get("bullets", [])
    date_range = job_dict.get("date", "")  # never invent employment dates

    company = "Company"
    title = ""  # never invent a job title
    location = None

    clean_hdrs = [
        h.strip() for h in headers
        if h.strip() and not any(k in h.lower() for k in ["experience", "work experience", "employment"])
    ]

    non_loc_hdrs = []
    for h in clean_hdrs:
        m_loc = re.search(LOC_REGEX, h)
        if m_loc and not location:
            location = m_loc.group(0).strip()
            rest = (h[:m_loc.start()] + ' ' + h[m_loc.end():]).strip()
            if rest:
                non_loc_hdrs.append(rest)
        elif not location and any(c.lower() in h.lower() for c in ["thailand", "pakistan", "egypt", "india", "remote"]):
            m_c = re.search(r'\b(Thailand|Pakistan|Egypt|India|Remote|USA|UK)\b', h, re.IGNORECASE)
            if m_c:
                location = m_c.group(0).strip()
                rest = (h[:m_c.start()] + ' ' + h[m_c.end():]).strip()
                if rest:
                    non_loc_hdrs.append(rest)
            else:
                non_loc_hdrs.append(h)
        else:
            non_loc_hdrs.append(h)

    # If exactly two non-loc headers: determine which is title and which is company
    if len(non_loc_hdrs) == 2:
        h1, h2 = non_loc_hdrs[0], non_loc_hdrs[1]
        h1_has_title = any(tw in h1.lower() for tw in TITLE_WORDS_LIST)
        h2_has_title = any(tw in h2.lower() for tw in TITLE_WORDS_LIST)
        if h1_has_title and not h2_has_title:
            title = h1
            company = h2
            non_loc_hdrs = []
        elif h2_has_title and not h1_has_title:
            title = h2
            company = h1
            non_loc_hdrs = []

    for h in non_loc_hdrs:
        if "," in h and any(tw in h.lower() for tw in TITLE_WORDS_LIST):
            parts = [p.strip() for p in h.split(",", 1)]
            if any(tw in parts[1].lower() for tw in TITLE_WORDS_LIST):
                company, title = parts[0], parts[1]
                continue
            elif any(tw in parts[0].lower() for tw in TITLE_WORDS_LIST):
                title, company = parts[0], parts[1]
                continue

        if "|" in h:
            parts = [p.strip() for p in h.split("|")]
            company = parts[0]
            if len(parts) > 1:
                title = parts[1]
            continue
        if "—" in h:
            parts = [p.strip() for p in h.split("—")]
            company = parts[0]
            if len(parts) > 1:
                title = parts[1]
            continue

        # Check title followed by ALL-CAPS or trailing company name: e.g. "Engineer PURELOGICS"
        m_end_comp = re.search(
            r'^(.*?' + TITLE_KEYWORDS + r'(?:\s*\(.*?\))?)\s+([A-Z0-9\-_]{2,25}|[A-Z][a-zA-Z0-9\-_]+(?:\s+[A-Z][a-zA-Z0-9\-_]+){1,3})$',
            h
        )
        if m_end_comp:
            cand_title = m_end_comp.group(1).strip()
            cand_comp = m_end_comp.group(2).strip()
            if cand_comp.lower() not in TITLE_WORDS_LIST:
                title = cand_title
                company = cand_comp
                continue

        # Check line starts with known title: e.g. "DataScientist Crypto-Express"
        m_start_title = re.search(r'^(Data\s*Scientist|AI\s*Engineer|Software\s*Engineer)\s+(.*)$', h, re.IGNORECASE)
        if m_start_title:
            title = m_start_title.group(1).strip()
            company = m_start_title.group(2).strip()
            continue

        if re.search(TITLE_KEYWORDS, h, re.IGNORECASE):
            title = h
        elif company == "Company":
            company = h

    # Clean company name of slide deck / link artifacts
    if company:
        company = re.sub(r'\s*-\s*(?:Pitch Deck|Slide Deck|Presentation)$', '', company, flags=re.IGNORECASE).strip()

    expanded_bullets = []
    for b in bullets:
        if len(b) > 200 and '. ' in b:
            sents = re.split(r'\.\s+(?=[A-Z])', b)
            for s in sents:
                clean_s = s.strip().rstrip('.')
                if len(clean_s) > 15:
                    expanded_bullets.append(clean_s)
        else:
            expanded_bullets.append(b)

    return ExperienceEntry(
        # "Company" is only an internal "not found yet" sentinel; emit blank
        # rather than a made-up label so the user sees what needs filling in.
        company=company[:80] if company and company != "Company" else "",
        title=title[:80] if title else "",
        location=location[:50] if location else None,
        date_range=date_range[:40],
        # Preserve whatever bullets were parsed; do not fabricate placeholder achievements.
        bullets=expanded_bullets
    )


def _extract_projects_deterministic(lines: List[str]) -> List[ProjectEntry]:
    """Universal project parser supporting both block-style projects and bulleted project lists."""
    clean_lines = [
        l.strip() for l in lines
        if l.strip() and not any(cl in clean_header_line(l).lower() for cl in KNOWN_SECTIONS['projects'])
    ]
    if not clean_lines:
        return []

    # Detect if Format B (Jillani: each bullet is a project like '• Project Name: Description')
    bullet_with_colon_count = sum(
        1 for l in clean_lines
        if re.match(BULLET_REGEX, l) and bool(re.search(r'^[•\-\*\u2022\u2023\u25E6\u2043\u2219\u25CF\u25AA\u25A0\u25C6\u25B6\u25BA\u2218\u00B7\u2013\u2014]\s*([A-Za-z0-9\s\-_/&]+(?:\([^\)]+\))?):\s*(.*)$', l))
    )

    projects: List[ProjectEntry] = []

    if bullet_with_colon_count >= 3:
        # Format B (bullet is project)
        curr_p: Optional[Dict[str, Any]] = None
        for l in clean_lines:
            is_bullet = bool(re.match(BULLET_REGEX, l))
            cl = re.sub(BULLET_REGEX, '', l).strip()
            m = re.match(r'^([A-Za-z0-9\s\-_/&]+(?:\([^\)]+\))?):\s*(.*)$', cl)
            if is_bullet and m:
                if curr_p:
                    projects.append(ProjectEntry(
                        name=curr_p['name'][:60],
                        technologies=curr_p['tech'][:120],
                        bullets=curr_p['bullets']
                    ))
                pname = m.group(1).strip()
                desc = m.group(2).strip()
                tech = ""  # never invent a tech stack
                p_m = re.search(r'\(([^)]+)\)', pname)
                if p_m:
                    tech = p_m.group(1).strip()
                    pname = pname[:p_m.start()].strip()
                curr_p = {'name': pname, 'tech': tech, 'bullets': [desc]}
            elif curr_p:
                curr_p['bullets'][-1] += ' ' + cl

        if curr_p:
            projects.append(ProjectEntry(
                name=curr_p['name'][:60],
                technologies=curr_p['tech'][:120],
                bullets=curr_p['bullets']
            ))
    else:
        # Format A (Abdullah: project header followed by sub-bullets)
        curr_proj: Optional[Dict[str, Any]] = None
        for l in clean_lines:
            is_bullet = bool(re.match(BULLET_REGEX, l))
            cl = re.sub(BULLET_REGEX, '', l).strip()

            if is_bullet:
                if not curr_proj:
                    curr_proj = {'header': 'Project', 'bullets': []}
                curr_proj['bullets'].append(cl)
            else:
                is_new_hdr = False
                if '|' in cl or re.search(r'\b(20\d\d|19\d\d)\b', cl):
                    is_new_hdr = True
                elif not (curr_proj and curr_proj['bullets']):
                    is_new_hdr = True
                elif any(k in cl for k in ['Python', 'FastAPI', 'React', 'LangChain', 'Docker', 'Gemini']):
                    if cl and not cl[0].islower() and not any(cl.lower().startswith(p) for p in ['using ', 'with ', 'by ', 'for ', 'to ', 'and ', 'in ', 'on ']):
                        is_new_hdr = True

                if is_new_hdr and curr_proj and curr_proj['bullets']:
                    projects.append(_build_project_entry(curr_proj))
                    curr_proj = {'header': cl, 'bullets': []}
                elif curr_proj and curr_proj['bullets']:
                    curr_proj['bullets'][-1] += ' ' + cl
                elif curr_proj:
                    curr_proj['header'] += ' ' + cl
                else:
                    curr_proj = {'header': cl, 'bullets': []}

        if curr_proj and curr_proj['bullets']:
            projects.append(_build_project_entry(curr_proj))

    return projects


def _build_project_entry(proj_dict: Dict[str, Any]) -> ProjectEntry:
    header = proj_dict.get("header", "Project")
    bullets = proj_dict.get("bullets", [])
    name = "Project"
    tech = ""  # never invent a tech stack the candidate did not list
    date_range = None

    clean_hdr = re.sub(r'/[a-zA-Z\-_◎⌢]+', ' ', header).strip()
    if "|" in clean_hdr:
        parts = [p.strip() for p in clean_hdr.split("|")]
        name = parts[0]
        if len(parts) > 1:
            tech = parts[1]
        if len(parts) > 2:
            date_range = parts[2]
    else:
        tech_match = re.search(r'\b(Python|FastAPI|React|LangChain|Docker|Go|Java|C\+\+|SQL|ChromaDB|Gemini|Qdrant|Nemotron|Deepgram|Groq)\b.*$', clean_hdr)
        if tech_match:
            name = clean_hdr[:tech_match.start()].strip()
            tech = clean_hdr[tech_match.start():].strip()
        else:
            name = clean_hdr

    return ProjectEntry(
        name=name[:60] if name else "Project",
        technologies=tech[:120] if tech else "",
        date_range=date_range,
        # Do not fabricate placeholder project bullets.
        bullets=bullets,
    )


def _extract_skills_deterministic(lines: List[str], coursework_lines: List[str] = None, candidate_context: str = "") -> SkillsSection:
    """Universal skills parser extracting key-value categories and falling back to standard sections."""
    clean_lines = [
        l.strip() for l in lines
        if l.strip() and not any(cl in clean_header_line(l).lower() for cl in KNOWN_SECTIONS['skills'])
    ]

    categories: List[SkillCategory] = []
    curr_cat: Optional[str] = None
    curr_skills: List[str] = []

    for line in clean_lines:
        clean_l = re.sub(BULLET_REGEX, '', line).strip()
        clean_l = re.sub(r'[\|_]+$', '', clean_l).strip()

        m = re.match(r'^([A-Za-z0-9\s/&\+\(\)\-]{2,45}):\s*(.*)$', clean_l)
        if not m:
            m = re.match(r'^(Languages|Frameworks|Tools|Platforms|Databases|Cloud|Libraries|ML Library\s*&\s*Frameworks|MLOps\s*&\s*Data Pipeline|CI/CD\s*&\s*Deployment|Monitoring\s*&\s*Reliability|Programming Languages|Developer Tools|Database Systems)\s+(.*)$', clean_l, re.IGNORECASE)

        if m:
            if curr_cat and curr_skills:
                categories.append(SkillCategory(
                    category_name=curr_cat.strip(),
                    skills=" ".join(curr_skills).strip()
                ))
            curr_cat = m.group(1).strip()
            val = m.group(2).strip()
            curr_skills = [val] if val else []
        elif curr_cat:
            curr_skills.append(clean_l)

    if curr_cat and curr_skills:
        categories.append(SkillCategory(
            category_name=curr_cat.strip(),
            skills=" ".join(curr_skills).strip()
        ))

    # Populate fallback standard fields from extracted categories
    languages, frameworks, tools, cloud = "", "", "", ""
    for cat in categories:
        name_lower = cat.category_name.lower()
        if "program" in name_lower or "language" in name_lower:
            languages = cat.skills
        elif "framework" in name_lower or "backend" in name_lower or "librar" in name_lower:
            frameworks = cat.skills if not frameworks else f"{frameworks}, {cat.skills}"
        elif "tool" in name_lower or "data" in name_lower or "devops" in name_lower:
            tools = cat.skills if not tools else f"{tools}, {cat.skills}"
        elif "cloud" in name_lower or "infra" in name_lower:
            cloud = cat.skills

    coursework = None
    if coursework_lines:
        cw_clean = [
            re.sub(BULLET_REGEX, '', l).strip() for l in coursework_lines
            if l.strip() and not any(cl in clean_header_line(l).lower() for cl in KNOWN_SECTIONS['coursework'])
        ]
        if cw_clean:
            coursework = " ".join(cw_clean).strip()

    return SkillsSection(
        # Never invent skills the candidate did not list; leave blank if absent.
        languages=languages,
        frameworks=frameworks,
        tools=tools,
        cloud=cloud if cloud else None,
        coursework=coursework,
        categories=categories
    )


def _extract_certifications_deterministic(lines: List[str]) -> List[CertificationEntry]:
    """Universal certifications parser handling multi-column and bulleted certifications."""
    clean_lines = [
        l.strip() for l in lines
        if l.strip() and not any(cl in clean_header_line(l).lower() for cl in KNOWN_SECTIONS['certifications'])
    ]
    if not clean_lines:
        return []

    certs: List[CertificationEntry] = []
    for line in clean_lines:
        items = re.split(r'[•\u2022\u25cf\u25aa\u25a0\u2217\u25ab]', line)
        for it in items:
            clean_it = it.strip().rstrip('.,;')
            clean_it = re.sub(BULLET_REGEX, '', clean_it).strip()
            if len(clean_it) > 3 and clean_header_line(clean_it).lower() not in KNOWN_SECTIONS['certifications']:
                issuer = None
                date = None
                p_m = re.search(r'\(([^)]+)\)', clean_it)
                if p_m:
                    inside = p_m.group(1).strip()
                    clean_it = clean_it[:p_m.start()].strip()
                    if re.search(r'\b(20\d\d|19\d\d)\b', inside):
                        date = inside
                    else:
                        issuer = inside
                elif ',' in clean_it:
                    parts = clean_it.rsplit(',', 1)
                    clean_it = parts[0].strip()
                    issuer = parts[1].strip()

                certs.append(CertificationEntry(name=clean_it, issuer=issuer, date=date))

    return certs


def _extract_summary_deterministic(lines: List[str]) -> Optional[str]:
    """Extracts candidate professional or executive summary."""
    clean_lines = [
        re.sub(BULLET_REGEX, '', l).strip() for l in lines
        if l.strip() and not any(cl in clean_header_line(l).lower() for cl in KNOWN_SECTIONS['summary'])
    ]
    if clean_lines:
        return " ".join(clean_lines).strip()
    return None


def _extract_list_section(lines: List[str], section_key: str) -> List[str]:
    """Universal parser for list-based sections like publications, awards, and leadership."""
    clean_lines = [
        l.strip() for l in lines
        if l.strip() and not any(cl in clean_header_line(l).lower() for cl in KNOWN_SECTIONS.get(section_key, []))
    ]
    if not clean_lines:
        return []

    items: List[str] = []
    curr_item = ""
    for l in clean_lines:
        is_bullet = bool(re.match(BULLET_REGEX, l))
        clean_l = re.sub(BULLET_REGEX, '', l).strip()
        clean_l = re.sub(r'\[\s*(?:PDF|GitHub|DOI|LinkedIn|Certificate|reference|Hackathon|Leaderboard)[^\]]*\]', '', clean_l).strip()

        is_new_entry = False
        if is_bullet:
            is_new_entry = True
        elif re.match(r'^(?:20\d\d|19\d\d)\b', clean_l):
            is_new_entry = True
        elif section_key == 'publications' and (re.match(r'^[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*(?:,\s*|\sand\s)', clean_l) or clean_l.startswith('"') or clean_l.startswith('\u201c')):
            is_new_entry = True
        elif not is_bullet and any(clean_l.startswith(w) for w in ['Volunteer,', 'Contingent Leader,', 'Tutor at', 'Awarded', 'Received']):
            is_new_entry = True
        elif not curr_item:
            is_new_entry = True

        if is_new_entry:
            if curr_item:
                items.append(curr_item.strip())
            curr_item = clean_l
        else:
            if curr_item:
                curr_item += " " + clean_l
            else:
                curr_item = clean_l

    if curr_item:
        items.append(curr_item.strip())

    # Keep short but real entries ("Chess", "Dutch", "IEEE"); only drop
    # single-character debris. The old `len > 5` cutoff silently deleted them.
    return [it for it in items if len(it.strip()) >= 2 and 'for a full list' not in it.lower()]


def parse_resume_deterministic(raw_text: str, candidate_context: str = "") -> ResumeAST:
    """Robust, universal deterministic resume parser supporting large variety of layouts with zero deletions."""
    clean_text = re.sub(r'^```[a-z]*\n?', '', raw_text.strip(), flags=re.MULTILINE)
    clean_text = re.sub(r'^```$', '', clean_text, flags=re.MULTILINE).strip()
    clean_text = fix_broken_ligatures(clean_text)

    # 1. Partition document into clean section blocks
    sections, header_lines, detected_order = split_sections(clean_text)

    # 2. Extract Contact Info
    contact = _extract_contact_info(header_lines, clean_text)

    # 3. Extract Core Sections
    education = _extract_education_deterministic(sections.get('education', []))
    experience = _extract_experience_deterministic(sections.get('experience', []))
    projects = _extract_projects_deterministic(sections.get('projects', []))
    skills = _extract_skills_deterministic(sections.get('skills', []), sections.get('coursework', []), candidate_context)
    certifications = _extract_certifications_deterministic(sections.get('certifications', []))
    summary = _extract_summary_deterministic(sections.get('summary', []))

    # 4. Extract Extended Sections (Publications, Awards, Leadership)
    publications = _extract_list_section(sections.get('publications', []), 'publications')
    awards = _extract_list_section(sections.get('awards', []), 'awards')
    leadership = _extract_list_section(sections.get('leadership', []), 'leadership')

    # 5. Extract Custom Sections for any other detected sections
    known_keys = set(KNOWN_SECTIONS.keys())
    custom_sections: Dict[str, List[str]] = {}
    for sec_key, sec_lines in sections.items():
        if sec_key not in known_keys and sec_lines:
            custom_sections[sec_key] = _extract_list_section(sec_lines, sec_key)

    # 6. Compute Profile & Section Order
    yoe = calculate_yoe(experience)
    current_year = datetime.now().year
    is_student = False
    for edu in education:
        years = re.findall(r'\b(20\d\d)\b', edu.grad_date or "")
        if years and max(int(y) for y in years) >= current_year:
            is_student = True
            break
    if not is_student and experience and all("intern" in j.title.lower() for j in experience):
        is_student = True

    profile = CandidateProfile.student if is_student else (CandidateProfile.experienced if yoe >= 1 else CandidateProfile.student)

    # Set page budget: if candidate has 5+ jobs or 10+ projects/bullets/publications, budget 2+ pages
    total_entries = len(experience) + len(projects) + len(publications) + len(awards)
    page_budget = 3 if total_entries >= 12 else (2 if (yoe >= 6 or total_entries >= 6 or len(certifications) >= 6) else 1)

    # Build section order preserving all detected populated sections
    section_order = []
    base_order = ["education", "skills", "experience", "projects"] if profile == CandidateProfile.student else ["experience", "skills", "education", "projects"]
    
    # Place core sections
    for s in base_order:
        if s in detected_order or (s == 'experience' and experience) or (s == 'education' and education) or (s == 'projects' and projects):
            if s not in section_order:
                section_order.append(s)

    # Append all other detected populated sections
    extra_checks = [
        ('certifications', certifications),
        ('publications', publications),
        ('awards', awards),
        ('leadership', leadership)
    ]
    for key, data in extra_checks:
        if data and key not in section_order:
            section_order.append(key)

    for cust_key in custom_sections:
        if cust_key not in section_order:
            section_order.append(cust_key)

    return ResumeAST(
        contact=contact,
        education=education,
        experience=experience,
        projects=projects,
        skills=skills,
        certifications=certifications,
        publications=publications,
        awards=awards,
        leadership=leadership,
        custom_sections=custom_sections,
        summary=summary,
        candidate_profile=profile,
        yoe=yoe,
        page_budget=page_budget,
        section_order=section_order
    )


def parse_resume(file_bytes: bytes, filename: str, candidate_context: str = "") -> ResumeAST:
    """Agent 1: Extracts and structures resume into canonical ResumeAST using LLM with deterministic fallback."""
    raw_text = extract_text_from_bytes(file_bytes, filename)

    # Always generate full deterministic AST first as complete, zero-loss ground truth
    det_ast = parse_resume_deterministic(raw_text, candidate_context)

    user_prompt = f"RESUME TEXT:\n{raw_text}\n\nADDITIONAL CANDIDATE CONTEXT:\n{candidate_context}"
    parsed_json = llm_gateway.complete_json(SYSTEM_PROMPT, user_prompt)

    if parsed_json:
        try:
            llm_ast = ResumeAST.model_validate(parsed_json)
            # Guard against LLM truncation: if LLM returned fewer jobs or projects than deterministic parser, preserve deterministic
            if len(llm_ast.experience) < len(det_ast.experience):
                logger.warning(f"LLM parsed {len(llm_ast.experience)} jobs vs deterministic {len(det_ast.experience)}. Preserving all deterministic jobs.")
                llm_ast.experience = det_ast.experience

            if len(llm_ast.projects) < len(det_ast.projects):
                logger.warning(f"LLM parsed {len(llm_ast.projects)} projects vs deterministic {len(det_ast.projects)}. Preserving all deterministic projects.")
                llm_ast.projects = det_ast.projects

            if len(llm_ast.certifications) < len(det_ast.certifications):
                llm_ast.certifications = det_ast.certifications

            # Always preserve extended sections from deterministic parser
            if det_ast.publications and not llm_ast.publications:
                llm_ast.publications = det_ast.publications
            if det_ast.awards and not llm_ast.awards:
                llm_ast.awards = det_ast.awards
            if det_ast.leadership and not llm_ast.leadership:
                llm_ast.leadership = det_ast.leadership
            if det_ast.custom_sections and not llm_ast.custom_sections:
                llm_ast.custom_sections = det_ast.custom_sections
            if det_ast.skills.coursework and not llm_ast.skills.coursework:
                llm_ast.skills.coursework = det_ast.skills.coursework
            if det_ast.skills.categories and not llm_ast.skills.categories:
                llm_ast.skills.categories = det_ast.skills.categories

            llm_ast.yoe = calculate_yoe(llm_ast.experience)
            llm_ast.candidate_profile = det_ast.candidate_profile
            llm_ast.page_budget = det_ast.page_budget
            llm_ast.section_order = det_ast.section_order

            logger.info("Successfully parsed resume using LLM agent with verified ground truth.")
            return llm_ast
        except Exception as e:
            logger.error(f"Pydantic validation failed for parsed resume: {e}")

    logger.info("Using universal deterministic resume parsing engine.")
    return det_ast
