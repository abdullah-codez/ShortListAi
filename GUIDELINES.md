# ATS-Ready Resume Builder: Comprehensive Guidelines for Building a resume.

## Executive Summary

The objective of this software is to transform candidate inputs into a high-impact, ATS-optimized, and professionally formatted engineering resume:

$$\text{[Job Description + Old Resume + Additional Candidate Context]} \longrightarrow \text{[ATS-Ready, Editable, Target-Tailored Resume]}$$

To ensure the output represents the gold standard in tech and engineering hiring, this implementation plan integrates the complete guidelines, formatting standards, and bullet-point writing methodologies defined by the [r/EngineeringResumes Wiki](https://old.reddit.com/r/EngineeringResumes/wiki/index).

---

## Part 1: Resume Writing Knowledge Base (from r/EngineeringResumes)

### 1. Fundamental Principles & ATS Reality
* **Purpose**: A resume is a **30-second elevator pitch on paper**, not an exhaustive career archive or job description. Its sole purpose is to secure an interview.
* **The ATS Myth Busted**: An Applicant Tracking System (ATS) is primarily a database and organizational tool used by recruiters. It parses text fields (contact, experience, education, skills). The resume must be:
  1. Easily **parsable** by software (clean linear hierarchy, standard headers, no graphical clutter).
  2. Instantly **skimmable** by a human recruiter or engineering hiring manager (clear visual hierarchy, high signal-to-noise ratio).
* **Length Rule**:
  * **Strictly 1 page** for students, new grads, entry-level, and mid-level engineers (<10 years of experience).
  * **2 pages maximum** only for senior/staff engineers (10+ years of experience) or individuals with extensive relevant scope.
  * *Rule of thumb*: 1 page per decade of experience.

---

### 2. Layout, Typography & Visual Standards
* **Single-Column Layout Only**: Multi-column layouts, tables, sidebars, text boxes, icons, and visual graphics break ATS parsers and confuse human readers.
* **Margins & White Space**:
  * Margins between **0.4 in and 0.75 in** (never below 0.4 in).
  * Line spacing minimum **1.07** to maintain breathing room.
  * Sufficient, consistent vertical white space between sections and job entries. No text cramming.
* **Typography**:
  * Clean, modern, highly readable fonts: Arial, Calibri, Bitstream Charter, Helvetica, or Lato.
  * Font size: **10.5 pt to 12 pt** for body text; section headers 12–14 pt; candidate name 16–20 pt.
  * Font color: **Black only**. No grey or low-contrast colors.
  * **Left-aligned text only**: Do **not** justify text (justification causes erratic word spacing and impairs readability).
* **Styling & Emphasis Rules**:
  * **No bolding inside bullet points**: Bolding words inside sentences is visually distracting. Bolding is reserved strictly for company names, job titles, degrees, and section headers.
  * **No excessive italics, underlines, or ALL CAPS**. If used, use them independently, never simultaneously.
  * Bullet points inherently provide indentation; do not add extra indentation to section blocks.

---

### 3. Contact Information Architecture
* **Placement**: Centered or left-aligned at the top of page 1.
* **Mandatory Elements**:
  1. **Full Name** (large, bold).
  2. **Email Address**: 1 modern email provider (Gmail, Outlook). No outdated providers (Yahoo, AOL, Hotmail). Avoid college emails post-graduation unless from an elite institution (MIT, CMU). Plain text format (e.g., `alex.smith@gmail.com`), not masked behind hyperlinked words like `[Email]`.
  3. **Location**: City, ST format (e.g., `Seattle, WA`). **Omit full street address and ZIP code**. *Rule*: Omit location if applying for remote jobs or relocating to prevent implicit geographical bias.
  4. **GitHub / Portfolio Links**: Display in plain text without protocols (e.g., `github.com/username` or `portfolio.com`, omitting `https://www.`).
* **Conditional Inclusions**:
  * **Work Authorization / Citizenship**: Explicitly state (e.g., `US Citizen`, `Permanent Resident`, `No Sponsorship Required`) if foreign-sounding name or international background may cause recruiter hesitation.
  * **Security Clearance**: Place prominently near the name (e.g., `Top Secret / SCI with Polygraph`).
* **Forbidden Elements**:
  * ❌ No photograph or headshot (causes immediate rejection in US/Canada due to anti-discrimination laws).
  * ❌ No phone label preambles (don't write `Phone:`, `Cell:`, `Mobile:`; phone numbers are often optional nowadays).
  * ❌ No full home street addresses.
  * ❌ No links to empty, dead, or unmaintained GitHub profiles.
  * ❌ No LinkedIn URL unless requested (recruiters search by candidate name directly).
  * ❌ No demographic details (age, marital status, religion, nationality, photos).

---

### 4. Strategic Section Ordering

The section hierarchy depends strictly on career stage:

```mermaid
flowchart TD
    subgraph Experienced["Experienced Engineers (Graduated + Working)"]
        E1[Contact Info] --> E2[Experience / Work Experience]
        E2 --> E3[Skills]
        E3 --> E4[Education]
    end

    subgraph Student["Students & New Grads"]
        S1[Contact Info] --> S2[Education]
        S2 --> S3[Experience / Internships]
        S3 --> S4[Projects]
        S4 --> S5[Skills]
    end

    subgraph CareerChanger["Career Changers / Minimal Experience"]
        C1[Contact Info] --> C2[Optional 2-Sentence Summary]
        C2 --> C3[Education / Bootcamps]
        C3 --> C4[Technical Projects]
        C4 --> C5[Work Experience]
        C5 --> C6[Skills]
    end
```

* **Standard Section Names**:
  * Use **Work Experience** or **Experience** (never *Professional Experience*, *Employment History*, or *Job History*).
  * Use **Projects** (never *Academic Projects*, *Personal Projects*, or *Selected Projects*).
  * Use **Skills** (never *Technical Skills* or *Relevant Skills*).
  * Use **Education**.
* **Forbidden Sections**:
  * ❌ **Summary / Objective**: Omit completely unless senior (10+ YoE) or changing careers.
  * ❌ **References**: Never include ("References available upon request" is obsolete).
  * ❌ **Spoken Languages**: Omit unless directly relevant to the role.
  * ❌ **Hobbies / Interests**: Omit from technical resumes.

---

### 5. Work Experience & Formatting Standards
* **Eligibility**: Only **paid** engineering/technical work and formal academic research belong in Work Experience.
* **Role Representation**: Clearly label contract roles and internships (e.g., *Software Engineering Intern*).
* **Date Conventions**:
  * Standard month abbreviations: `Jan`, `Feb`, `Mar`, `Apr`, `May`, `June`, `July`, `Aug`, `Sept`, `Oct`, `Nov`, `Dec` (no trailing periods).
  * Full 4-digit years (e.g., `2023`, never `'23`).
  * En-dash with spaces: `Mar 2022 – Present` (not hyphens `-` or "to").
  * Use **Present** (never *Current*, *Now*, or *Ongoing*).
  * Dates must be **strictly right-aligned** to the page margin.
  * Bullet text must not extend further right than the dates.

---

### 6. The Bullet Point Engineering Formula

Every bullet point is an accomplishment statement demonstrating mastery, problem-solving, and measurable value.

#### Structural Rules:
1. **Length**: 1–2 lines per bullet point. Exactly 1 sentence per bullet.
2. **No Orphan Words**: Do not let a bullet spill over to a second line with only 1–4 words (wastes valuable vertical space).
3. **No Personal Pronouns**: Never use *I, we, us, my, our*.
4. **No Ending Periods**: Bullet points are concise statements/fragments, not narrative sentences. End without a period.
5. **Numerical Digits**: Always use digits instead of words (`8` instead of *eight*, `40%` instead of *forty percent*).
6. **No Jargon/Acronym Overload**: Do not use internal proprietary company abbreviations that external managers cannot understand.

#### Writing Formulas:
* **Google's XYZ Formula**:
  $$\text{Accomplished [X] as measured by [Y], by doing [Z]}$$
* **STAR / CAR Formula**:
  $$\text{Situation/Challenge} \longrightarrow \text{Action (Engineering details)} \longrightarrow \text{Result (Quantified business/technical outcome)}$$
* **Metric Front-Loading**: Whenever metrics are available, emphasize them early in the bullet for immediate recruiter impact.
* **Focus on Engineering Depth, Not Tool Operation**:
  * *Weak*: "Designed parts in SolidWorks."
  * *Strong*: "Designed 3 custom aluminum packaging enclosures in SolidWorks and performed FEA static stress analysis in ANSYS, reducing prototype material costs by 18%."

#### Action Verbs & Vocabulary Rules:
* **Every bullet must start with a past-tense strong action verb**:
  * *Strong Verbs*: `Analyzed`, `Architected`, `Automated`, `Built`, `Created`, `Decreased`, `Designed`, `Developed`, `Implemented`, `Improved`, `Optimized`, `Refactored`, `Reduced`.
  * *Banned Weak/Passive Verbs*: `Assisted`, `Aided`, `Worked on`, `Helped`, `Participated`, `Collaborated with`, `Coded`, `Ran`, `Learned`.
  * *Banned Pompous/Buzzword Verbs*: `Utilized` (strictly banned), `Leveraged`, `Spearheaded`, `Revolutionized`, `Orchestrated`, `Synergized`, `Pioneered`.
  * *Banned Adverbs & Subjective Adjectives*: `Successfully`, `Diligently`, `Innovatively`, `Expertly`, `Disruptive`, `Passionate`.

#### Canonical Terminology & Capitalization Checklist:
* `C, C++` (never `C/C++`)
* `JavaScript, TypeScript` (never `JavaScript/TypeScript`)
* `HTML, CSS` (never `HTML/CSS`)
* `React` (never `React.js`)
* `Go` (never `Golang`)
* `Docker`, `Kubernetes`, `Git`, `Linux`, `Bash`
* `pandas`, `NumPy`, `scikit-learn`, `PyTorch`, `TensorFlow`
* `PostgreSQL`, `MongoDB`, `Redis`
* `SolidWorks`, `AutoCAD`, `MATLAB`, `CATIA V5`

---

### 7. Skills Section Standards
* **Title**: `Skills`
* **Format**: Maximum 3–4 lines, single-column, categorized.
* **Delimiters**: Comma-separated (no vertical pipes `|`, slashes `/`, or sub-bullets).
* **Suggested Categories**:
  * `Languages`: Python, C++, Go, TypeScript, SQL
  * `Frameworks & Libraries`: React, Node.js, FastAPI, PyTorch, Docker
  * `Tools & Technologies`: Git, AWS, Kubernetes, CI/CD, PostgreSQL
* **Exclusions**:
  * ❌ No soft skills (*leadership, team player, fast learner, communication*).
  * ❌ No assumed baseline tools (*VS Code, Microsoft Office, Windows, Eclipse*).
  * ❌ No self-assessed ratings (*5/5 stars, Expert, Advanced, Intermediate*).
  * ❌ No repository websites (*write Git, not GitHub/GitLab*).

---

### 8. Projects Section Standards
* **Title**: `Projects`
* **Eligibility**: Personal projects, hackathons, open-source contributions, engineering competition teams (FSAE, Robotics).
* **Exclusions**: No mandatory coursework assignments or generic beginner tutorial clones (e.g., standard To-Do apps).
* **Bullet Format**: 2–3 bullets per project focusing on architecture, engineering trade-offs, and user adoption/results.
* **Format**: Project title in Title Case, followed by technologies used (e.g., **Distributed Task Queue** | *Go, Redis, Docker*). No dates or roles needed for solo personal projects. Include clickable GitHub repository or live deployment links.

---

### 9. Education Section Standards
* **Title**: `Education`
* **Content**:
  * Degree: **Bachelor of Science in Computer Science** (not *Bachelor's*).
  * University name and location (omit location if in university name, e.g., *UC Berkeley*).
  * Graduation Date: `Expected May 2026` or `May 2024` (no date ranges, no start dates).
  * Reverse chronological order.
  * **GPA**: Include only if $\ge 3.75$ (or top-tier honors); omit once in first full-time role.
  * Omit high school education completely.
  * Omit generic coursework; include only highly specialized/unique subjects (e.g., *Autonomous Robotic Systems*).

---

## Part 2: Software System Architecture & Implementation Plan

```mermaid
graph TD
    A[Inputs: Old Resume + Job Description + Candidate Context] --> B[Module 1: Ingestion & Document Parser]
    B --> C[Module 2: Job Description Semantic Analyzer]
    B --> D[Module 3: Profile & Experience Knowledge Graph]
    C & D --> E[Module 4: Gap Analysis & Relevance Ranking Engine]
    E --> F[Module 5: STAR/XYZ Content Generation Engine]
    F --> G[Module 6: ATS & r/EngineeringResumes Rule Linter]
    G -- "Fails Lint Rules" --> F
    G -- "Passes All Checks" --> H[Module 7: Output Formatter & Exporter]
    H --> I[Output: LaTeX / DOCX / Editable ATS-Ready Resume]
```

### Module 1: Ingestion & Document Parser
* **Responsibilities**:
  * Parse existing candidate resume from multiple input formats: PDF, DOCX, TXT, LaTeX, Markdown.
  * Normalize parsed content into a structured intermediate representation (AST / JSON Schema):
    ```json
    {
      "contact": { "name": "", "email": "", "location": "", "links": [], "clearance": "", "work_auth": "" },
      "education": [{ "institution": "", "degree": "", "grad_date": "", "gpa": "", "honors": [] }],
      "experience": [{ "company": "", "title": "", "location": "", "start_date": "", "end_date": "", "bullets": [] }],
      "projects": [{ "name": "", "technologies": [], "url": "", "bullets": [] }],
      "skills": { "languages": [], "frameworks": [], "tools": [] }
    }
    ```
  * Ingest unstructured supplementary notes (candidate technical context, unlisted achievements, performance review snippets, metrics).

---

### Module 2: Job Description Semantic Analyzer
* **Responsibilities**:
  * Extract hard technical requirements (languages, architectures, frameworks, infrastructure).
  * Determine role seniority (Junior, Mid, Senior/Staff) to establish optimal resume page budget (1 page vs 2 pages).
  * Identify core domain problems and deliverables emphasized in the posting.
  * Generate a semantic keyword index for contextual inclusion (strictly avoiding keyword stuffing).

---

### Module 3 & 4: Gap Analysis & Relevance Matching
* **Responsibilities**:
  * Map candidate's past work experiences and projects against the target role requirements.
  * Rank experiences and projects by relevance score:
    * Select top 3–4 most impactful positions.
    * Prioritize projects directly demonstrating target tech stack.
  * Recommend optimal section ordering (Experienced vs Student vs Career Changer).

---

### Module 5: STAR / XYZ Content Transformation Engine
* **Responsibilities**:
  * Rewrite raw bullets using the Google XYZ or STAR framework.
  * Enforce past-tense active engineering verbs (e.g., *Architected*, *Built*, *Optimized*).
  * Transform passive statements into concrete achievements with metrics.
  * Clean up prohibited patterns:
    * Strip personal pronouns (*I, we, our*).
    * Strip filler adverbs (*successfully, efficiently*).
    * Strip weak verbs (*worked on, assisted with, utilized*).
    * Enforce canonical capitalization (*C, C++*, *JavaScript*, *PyTorch*, *React*).
    * Eliminate terminal periods on bullets.

---

### Module 6: Rule Validation & Linter Engine (r/EngineeringResumes Rulebook)
Before final generation, the resume undergoes rigorous automated linting:

| Rule Check | Validation Criteria | Automated Remedy |
| :--- | :--- | :--- |
| **Page Budget** | $\le 1$ page for $<10$ YoE; $\le 2$ pages for senior | Prune lower-ranked bullets; trim verbose descriptions |
| **Weak Verb Check** | Scans for *utilized, assisted, helped, participated* | Replaces with specific engineering action verbs |
| **Adverb / Fluff Check** | Scans for *successfully, quickly, innovatively* | Removes fluff words; prompts for metrics |
| **Line Overflow / Orphan Check** | Detects 2nd-line wrap with $<5$ words | Condenses sentence or rephrases to fit 1 line |
| **Date Alignment & En-Dash** | Checks format `Mon YYYY – Present` | Normalizes to abbreviated months and en-dashes |
| **Skills Sanity Check** | Detects soft skills, ratings, or IDEs | Removes soft skills; reformats into $\le 3$ comma-separated lines |
| **Contact Sanitization** | Checks for photos, full addresses, phone tags | Strips address, strips labels, normalizes URLs |

---

### Module 7: Output Formatter & Exporter
* **Editable Targets**:
  1. **Standard LaTeX (`.tex`)**: Based on the canonical `r/EngineeringResumes` LaTeX template (Overleaf compatible, compile-tested with `pdflatex`).
  2. **Microsoft Word (`.docx`)**: Clean single-column layout with right-aligned tabs for dates, 0.5-inch margins, and standard styling.
  3. **Clean Markdown (`.md`) / HTML Preview**: Instant in-browser/chat preview for review and adjustments.

---

## Part 3: Phased Implementation Roadmap

```mermaid
flowchart LR
    P1[Phase 1: Schemas & Knowledge Engine] --> P2[Phase 2: Ingestion & JD Parser]
    P2 --> P3[Phase 3: STAR/XYZ Transformation]
    P3 --> P4[Phase 4: ATS Linter & Rule Engine]
    P4 --> P5[Phase 5: Document Exporters]
    P5 --> P6[Phase 6: Integration & Verification]
```

* **Phase 1: Data Contracts & Knowledge System**
  * Define strict JSON schemas for resumes, job descriptions, and parsed candidate context.
  * Build the canonical dictionary of strong action verbs, banned verbs, tool spellings, and formatting constraints.
* **Phase 2: Parsing & Semantic Extraction**
  * Implement text and document extractors for existing resumes and job postings.
  * Build semantic matcher to identify key alignment points.
* **Phase 3: Content Transformation & Bullet Rewriting**
  * Develop LLM prompt pipeline grounded in r/EngineeringResumes rules (STAR, XYZ, CAR).
  * Implement metric integration and context synthesizer.
* **Phase 4: Rule Linter & Verification Engine**
  * Implement deterministic linting rules (orphan words, verb checks, date formatters, punctuation checkers).
* **Phase 5: Export Generation**
  * Build templating engines for `.tex`, `.docx`, and clean `.pdf`.
* **Phase 6: End-to-End Integration & CLI/UI Harness**
  * Connect pipeline: Input $\rightarrow$ Parse $\rightarrow$ Synthesize $\rightarrow$ Lint $\rightarrow$ Export.

---

## Review & Next Steps

This plan documents all required resume engineering principles and maps them directly into our software design.
**Please review this implementation plan. Once you give the go-ahead, we can proceed to the next step.**

