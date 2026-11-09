# Master Resume Template & Styling Specification: Jake's Resume (Single Column)

## Executive Summary

This document establishes the official LaTeX formatting, typography, styling, and structural specification for our ATS-ready resume software. 

Our core template engine is grounded in **Jake Gutierrez's Single Column Resume Template** ([`template.tex`](file:///d:/Github%20Projects/ATS_Resume/template.tex) / [jakegut/resume](https://github.com/jakegut/resume)), universally recognized across the [r/EngineeringResumes](https://old.reddit.com/r/EngineeringResumes/wiki/index) community as the gold standard for software and hardware engineers.

By synthesizing the structural elegance of Jake's template with the domain rules from **[`GUIDELINES.md`](file:///d:/Github%20Projects/ATS_Resume/GUIDELINES.md)** and the technical parsing realities from **[`ATS.md`](file:///d:/Github%20Projects/ATS_Resume/ATS.md)**, this document specifies the exact design, formatting conventions, and programmatic rules required to produce a mathematically balanced, 1-page, ATS-proof resume.

---

## 1. Lineage & Why Jake's Resume is the Industry Standard

Jake's template (derived from Sourabh Bajaj's classic `sb2nov/resume`) succeeds where most modern resume templates fail because it eliminates the graphical traps of Canva, Word, and multi-column designs:

1. **Strict Single-Column Architecture**: Eliminates ATS parser column-merging errors and allows human screeners to scan vertically in a natural F-pattern.
2. **Tabular Right-Alignment Without Tables**: Anchors dates and locations to the right margin using LaTeX `tabular*` with `\extracolsep{\fill}`, preserving document flow without creating rigid table grids that confuse text extractors.
3. **Native Unicode Text Generation (`glyphtounicode`)**: Ensures character glyphs (ligatures like "fi", "fl", hyphens, quotes) are mapped directly to standard Unicode bytes in the generated PDF.
4. **Optimal Information Density**: Operates with 0.5-inch margins and tight itemized spacing, allowing 12–16 high-impact STAR/XYZ bullet points to fit comfortably on a single page.

---

## 2. Technical Anatomy of `template.tex`

### 2.1 Preamble & ATS Unicode Encoding
```latex
\documentclass[letterpaper,11pt]{article}
\usepackage{latexsym}
\usepackage[empty]{fullpage}
\usepackage{titlesec}
\usepackage{marvosym}
\usepackage[usenames,dvipsnames]{color}
\usepackage{verbatim}
\usepackage{enumitem}
\usepackage[hidelinks]{hyperref}
\usepackage{fancyhdr}
\usepackage[english]{babel}
\usepackage{tabularx}
\input{glyphtounicode}

% Ensure generated PDF is machine readable / ATS parsable
\pdfgentounicode=1
```
* **`\pdfgentounicode=1`**: **MANDATORY FOR ATS COMPLIANCE.** Without this command, `pdflatex` can embed custom font glyph indices instead of standard UTF-8 characters. ATS parsers reading the raw PDF stream would extract gibberish instead of plain text words.
* **`\usepackage[hidelinks]{hyperref}`**: Allows embedded URLs (email, GitHub, LinkedIn, portfolio) while removing colored borders or underline boxes that visually clutter human review.

### 2.2 Geometry & Margins
```latex
\addtolength{\oddsidemargin}{-0.5in}
\addtolength{\evensidemargin}{-0.5in}
\addtolength{\textwidth}{1in}
\addtolength{\topmargin}{-.5in}
\addtolength{\textheight}{1.0in}
\urlstyle{same}
\raggedbottom
\raggedright
\setlength{\tabcolsep}{0in}
```
* **Margins**: Exactly **0.5 inches (36 pt)** on all four sides. This satisfies the `GUIDELINES.md` requirement ($0.4\text{ in} \le \text{margin} \le 0.75\text{ in}$) and maximizes printable area while maintaining balanced white space.
* **`\raggedright` & `\raggedbottom`**: Prevents awkward text justification and irregular inter-word spacing.

### 2.3 Section Headers
```latex
\titleformat{\section}{
  \vspace{-4pt}\scshape\raggedright\large
}{}{0em}{}[\color{black}\titlerule \vspace{-5pt}]
```
* Renders section titles in **Small Capitals (`\scshape`)**, large font size (~13–14pt), followed immediately by a thin black horizontal divider rule (`\titlerule`).
* Creates clear visual separation between sections for rapid 6-second human scanning.

### 2.4 Structural Custom Commands
| Command | Arguments | Purpose & Layout Behavior |
| :--- | :--- | :--- |
| `\resumeSubheading` | `{arg1}{arg2}{arg3}{arg4}` | Used for **Jobs & Education**. Row 1: **Company/School** (left, bold) + **Location/Dates** (right, regular). Row 2: *Title/Degree* (left, italic small) + *Dates/Location* (right, italic small). |
| `\resumeProjectHeading` | `{arg1}{arg2}` | Used for **Projects**. Row 1: **Project Title** $|$ *Tech Stack* (left) + **Date Range** (right, regular). |
| `\resumeSubSubheading` | `{arg1}{arg2}` | Used for **Role Promotions** within the same company. |
| `\resumeItem` | `{arg1}` | Standard single bullet item with `\vspace{-2pt}` padding. |

---

## 3. Upgrading `template.tex` to Meet `GUIDELINES.md` & `ATS.md`

While Jake's original template provides an exceptional layout, the sample code in `template.tex` contains legacy practices that contradict modern `r/EngineeringResumes` and ATS standards. Our system applies the following strict upgrades:

```mermaid
flowchart TD
    subgraph OriginalJake["Original template.tex Legacy Flaws"]
        O1["Underlined hyperlinks (\underline{...})"]
        O2["College email & non-local phone number"]
        O3["Periods in month abbreviations (Aug., Sep.)"]
        O4["Section titled 'Technical Skills' with IDEs listed"]
        O5["Typo syntax: C/C++, HTML/CSS"]
        O6["Duty-based weak bullets ('Communicate with managers...')"]
    end

    subgraph Modernized["Our Upgraded Master Specification"]
        M1["Clean un-underlined plain text links"]
        M2["Modern email (Gmail/Outlook), City, ST, Work Auth/Clearance"]
        M3["Standard unpunctuated months (Aug 2018 -- Present)"]
        M4["Section titled 'Skills' without IDEs or soft skills"]
        M5["Canonical syntax: C, C++, HTML, CSS, React, Docker"]
        M6["Google XYZ / STAR bullets starting with strong past verbs"]
    end

    OriginalJake -->|Enforce Guidelines & ATS Rules| Modernized
```

### 3.1 Contact Header Block
* **Original Jake's**:
  ```latex
  \begin{center}
      \textbf{\Huge \scshape Jake Ryan} \\ \vspace{1pt}
      \small 123-456-7890 $|$ \href{mailto:x@x.com}{\underline{jake@su.edu}} $|$ 
      \href{https://linkedin.com/in/...}{\underline{linkedin.com/in/jake}} $|$
      \href{https://github.com/...}{\underline{github.com/jake}}
  \end{center}
  ```
* **Our Upgraded Specification**:
  ```latex
  \begin{center}
      \textbf{\Huge \scshape FIRSTNAME LASTNAME} \\ \vspace{2pt}
      \small City, ST $|$ \href{mailto:email@domain.com}{email@domain.com} $|$ 
      \href{https://github.com/username}{github.com/username} $|$ 
      \href{https://linkedin.com/in/username}{linkedin.com/in/username} $|$
      \href{https://portfolio.com}{portfolio.com} $|$
      \textbf{US Citizen / Clearable}
  \end{center}
  ```
  * ❌ **No underlines**: `\underline` creates visual clutter. Hyperlinks are active but visually clean.
  * ❌ **No phone label preambles**: Omit `Phone:` or `Mobile:`.
  * ✅ **Anti-Bias Location**: `City, ST` included if local to job posting; omitted if remote/relocating.
  * ✅ **Work Authorization / Clearance**: Prominently displayed if relevant to eliminate recruiter hesitation.

### 3.2 Date Formatting Conventions
* **En-Dash Usage**: In LaTeX, double hyphen `--` compiles to an en-dash (`–`).
* **Abbreviation Standards**: Unpunctuated standard months:
  $$\text{Jan, Feb, Mar, Apr, May, June, July, Aug, Sept, Oct, Nov, Dec}$$
  * *Correct*: `June 2021 -- Present` (compiles to *June 2021 – Present*).
  * *Incorrect*: `Jun. 2021 - Current` or `Summer 2021`.
* **Right-Alignment**: Dates must always be placed in argument `#2` of `\resumeSubheading` or `\resumeProjectHeading` to guarantee flush alignment with the right margin.

### 3.3 Dynamic Section Ordering
The software dynamically orders the LaTeX sections based on candidate seniority:
1. **Experienced Candidate ($>1$ full-time job / graduated)**:
   $$\text{Experience} \longrightarrow \text{Skills} \longrightarrow \text{Education} \longrightarrow \text{Projects (if space)}$$
2. **Student / New Grad ($<1$ full-time role)**:
   $$\text{Education} \longrightarrow \text{Experience} \longrightarrow \text{Projects} \longrightarrow \text{Skills}$$
3. **Career Changer**:
   $$\text{Summary (2 sentences)} \longrightarrow \text{Education / Certifications} \longrightarrow \text{Projects} \longrightarrow \text{Experience} \longrightarrow \text{Skills}$$

### 3.4 Section Names & Content Rules
* **Section Names**: Strictly use `Experience` (or `Work Experience`), `Skills`, `Projects`, `Education`.
* **Skills Section Rules**:
  * Title: `\section{Skills}` (never `Technical Skills`).
  * Max 3–4 lines. Single-column format.
  * Comma-separated. **No slashes (`/`)**:
    * `C, C++` (never `C/C++`).
    * `HTML, CSS` (never `HTML/CSS`).
    * `JavaScript, TypeScript` (never `JavaScript/TypeScript`).
  * **Zero IDEs or Basic Tools**: Remove `VS Code`, `IntelliJ`, `Eclipse`, `Word`, `Windows`.
  * **Zero Soft Skills**: Remove `Leadership`, `Agile`, `Team Player`.

### 3.5 Bullet Point Formulation (STAR / Google XYZ)
Each `\resumeItem{...}` must strictly adhere to the formula:
$$\text{Strong Past-Tense Verb} + \text{Technical Task / Scope} + \text{Quantifiable Metric / Outcome}$$
* **Grammar Constraints**:
  * **Past tense verbs only**: `Architected`, `Automated`, `Built`, `Designed`, `Developed`, `Implemented`, `Optimized`, `Refactored`.
  * **Strictly banned verbs**: `Utilized` (strictly forbidden), `Assisted`, `Helped`, `Worked on`, `Collaborated with`.
  * **No ending periods**: Bullets are concise statements, not conversational sentences.
  * **No orphan wrap lines**: A bullet must never spill onto a 2nd line with only 1–4 words.

---

## 4. Algorithmic Page Budgeting Engine (Guaranteed 1-Page Fit)

To ensure our software generates a resume that **never spills onto page 2** while completely filling page 1, the code generator applies mathematical layout budgeting:

### 4.1 Vertical Dimension Budget (Letter Paper = 792 pt)
| Layout Element | Vertical Dimension | Calculation Formula |
| :--- | :--- | :--- |
| **Top & Bottom Margins** | 72 pt | $2 \times 0.5\text{ in} = 72\text{ pt}$ |
| **Usable Body Height** | 720 pt | $792 - 72 = 720\text{ pt}$ |
| **Contact Header Block** | ~55 pt | Name (20pt) + Links (12pt) + Spacing (23pt) |
| **Section Dividers (4 sections)** | ~100 pt | $4 \times (14\text{pt font} + 5\text{pt rule} + 6\text{pt margin}) = 100\text{ pt}$ |
| **Subheadings (Job/Project/School)** | ~150 pt | $6\text{ entries} \times 25\text{ pt} = 150\text{ pt}$ |
| **Available Bullet Height** | **~415 pt** | $720 - 55 - 100 - 150 = 415\text{ pt}$ |

### 4.2 Bullet & Line Budgeting Rules
* Standard 11pt line height in LaTeX itemize $\approx 13.5\text{ pt}$.
* Available bullet lines on 1 page = $\frac{415\text{ pt}}{13.5\text{ pt}} \approx \mathbf{30\text{ to }32\text{ total text lines}}$.
* **Optimal Allocation**:
  * **Job 1 (Most Recent / Relevant)**: 4–5 bullets ($\approx 5\text{ lines}$).
  * **Job 2**: 3–4 bullets ($\approx 4\text{ lines}$).
  * **Job 3**: 2–3 bullets ($\approx 3\text{ lines}$).
  * **Project 1**: 2–3 bullets ($\approx 3\text{ lines}$).
  * **Project 2**: 2 bullets ($\approx 2\text{ lines}$).
  * **Skills**: 3 categorized lines.
  * **Education**: 2–3 lines.
  * **Total Lines**: $\mathbf{38\text{ to }42\text{ lines}}$ $\longrightarrow$ **Flawlessly fills 1 page (98%–100% density)**.

### 4.3 Programmatic Vertical Spacing Knobs
If content is slightly over or under budget, the generation engine programmatically tunes these specific LaTeX parameters:
* Line spacing tweak: `\begin{itemize}[leftmargin=0.15in, itemsep=-2pt, topsep=0pt]`
* Section spacing tweak: `\titleformat{\section}{\vspace{-5pt}\scshape\raggedright\large}{}{0em}{}[\color{black}\titlerule \vspace{-6pt}]`
* Margin fine-tuning: Flex margins between `0.45in` and `0.55in` if line count requires micro-adjustments.

---

## 5. Master Upgraded LaTeX Template (`master_template.tex`)

Below is the production-ready LaTeX template that our software's generation engine will populate:

```latex
%-------------------------
% Master ATS-Compliant Resume Template
% Grounded in: Jake Gutierrez (jakegut/resume) & r/EngineeringResumes
% License: MIT
%------------------------

\documentclass[letterpaper,11pt]{article}

\usepackage{latexsym}
\usepackage[empty]{fullpage}
\usepackage{titlesec}
\usepackage{marvosym}
\usepackage[usenames,dvipsnames]{color}
\usepackage{verbatim}
\usepackage{enumitem}
\usepackage[hidelinks]{hyperref}
\usepackage{fancyhdr}
\usepackage[english]{babel}
\usepackage{tabularx}
\input{glyphtounicode}

% Ensure PDF is fully machine-readable and ATS-parsable
\pdfgentounicode=1

%----------PAGE SETUP----------
\pagestyle{fancy}
\fancyhf{}
\fancyfoot{}
\renewcommand{\headrulewidth}{0pt}
\renewcommand{\footrulewidth}{0pt}

% Margins: exactly 0.5 inches
\addtolength{\oddsidemargin}{-0.5in}
\addtolength{\evensidemargin}{-0.5in}
\addtolength{\textwidth}{1in}
\addtolength{\topmargin}{-.5in}
\addtolength{\textheight}{1.0in}

\urlstyle{same}
\raggedbottom
\raggedright
\setlength{\tabcolsep}{0in}

%----------SECTIONS FORMATTING----------
\titleformat{\section}{
  \vspace{-5pt}\scshape\raggedright\large
}{}{0em}{}[\color{black}\titlerule \vspace{-5pt}]

%----------CUSTOM MACROS----------
\newcommand{\resumeItem}[1]{
  \item\small{
    {#1 \vspace{-2pt}}
  }
}

\newcommand{\resumeSubheading}[4]{
  \vspace{-2pt}\item
    \begin{tabular*}{0.97\textwidth}[t]{l@{\extracolsep{\fill}}r}
      \textbf{#1} & #2 \\
      \textit{\small#3} & \textit{\small #4} \\
    \end{tabular*}\vspace{-7pt}
}

\newcommand{\resumeProjectHeading}[2]{
  \vspace{-2pt}\item
    \begin{tabular*}{0.97\textwidth}[t]{l@{\extracolsep{\fill}}r}
      \small#1 & #2 \\
    \end{tabular*}\vspace{-7pt}
}

\renewcommand\labelitemii{$\vcenter{\hbox{\tiny$\bullet$}}$}

\newcommand{\resumeSubHeadingListStart}{\begin{itemize}[leftmargin=0.15in, label={}]}
\newcommand{\resumeSubHeadingListEnd}{\end{itemize}}
\newcommand{\resumeItemListStart}{\begin{itemize}[leftmargin=0.15in, itemsep=1pt, topsep=1pt]}
\newcommand{\resumeItemListEnd}{\end{itemize}\vspace{-5pt}}

%-------------------------------------------
%%%%%%  RESUME CONTENT STARTS HERE  %%%%%%%%%
%-------------------------------------------
\begin{document}

%----------HEADING----------
\begin{center}
    \textbf{\Huge \scshape {{ contact.name }}} \\ \vspace{2pt}
    \small {{ contact.location }} $|$ 
    \href{mailto:{{ contact.email }}}{ {{ contact.email }} }
    {% if contact.phone %} $|$ {{ contact.phone }} {% endif %}
    {% if contact.github %} $|$ \href{https://{{ contact.github }}}{ {{ contact.github }} } {% endif %}
    {% if contact.linkedin %} $|$ \href{https://{{ contact.linkedin }}}{ {{ contact.linkedin }} } {% endif %}
    {% if contact.portfolio %} $|$ \href{https://{{ contact.portfolio }}}{ {{ contact.portfolio }} } {% endif %}
    {% if contact.work_auth %} \\ \vspace{1pt} \textbf{ {{ contact.work_auth }} } {% endif %}
\end{center}

{# Dynamic Section Ordering Handled Programmatically #}

%-----------EXPERIENCE-----------
\section{Experience}
  \resumeSubHeadingListStart
    {% for job in experience %}
    \resumeSubheading
      { {{ job.company }} }{ {{ job.location }} }
      { {{ job.title }} }{ {{ job.date_range }} }
      \resumeItemListStart
        {% for bullet in job.bullets %}
        \resumeItem{ {{ bullet }} }
        {% endfor %}
      \resumeItemListEnd
    {% endfor %}
  \resumeSubHeadingListEnd

%-----------PROJECTS-----------
\section{Projects}
  \resumeSubHeadingListStart
    {% for project in projects %}
    \resumeProjectHeading
      {\textbf{ {{ project.name }} } $|$ \emph{ {{ project.technologies }} }}{ {{ project.date_range }} }
      \resumeItemListStart
        {% for bullet in project.bullets %}
        \resumeItem{ {{ bullet }} }
        {% endfor %}
      \resumeItemListEnd
    {% endfor %}
  \resumeSubHeadingListEnd

%-----------SKILLS-----------
\section{Skills}
 \begin{itemize}[leftmargin=0.15in, label={}]
    \small{\item{
     \textbf{Languages}{: {{ skills.languages }}} \\
     \textbf{Frameworks \& Libraries}{: {{ skills.frameworks }}} \\
     \textbf{Developer Tools}{: {{ skills.tools }}} \\
     {% if skills.cloud %}\textbf{Cloud \& Infrastructure}{: {{ skills.cloud }}}{% endif %}
    }}
 \end{itemize}

%-----------EDUCATION-----------
\section{Education}
  \resumeSubHeadingListStart
    {% for edu in education %}
    \resumeSubheading
      { {{ edu.institution }} }{ {{ edu.location }} }
      { {{ edu.degree }} }{ {{ edu.grad_date }} }
    {% endfor %}
  \resumeSubHeadingListEnd

\end{document}
```

---

## 6. Programmatic AST to LaTeX Mapping & Escaping Rules

When compiling the parsed resume AST into LaTeX, special reserved characters must be strictly escaped to avoid compilation failure:

| Special Character | Raw Text Input | Escaped LaTeX Output |
| :---: | :---: | :---: |
| Ampersand | `&` | `\&` |
| Percent | `%` | `\%` |
| Dollar Sign | `$` | `\$` |
| Hash / Octothorpe | `#` | `\#` |
| Underscore | `_` | `\_` |
| Curly Braces | `{` or `}` | `\{` or `\}` |
| Tilde | `~` | `\textasciitilde{}` |
| Caret | `^` | `\textasciicircum{}` |
| Backslash | `\` | `\textbackslash{}` |

### Summary Checklist for Code Generation
- [x] Use `\pdfgentounicode=1` to guarantee ATS plain text parsing.
- [x] Set uniform 0.5-inch margins with `fullpage` and explicit offset lengths.
- [x] Enforce single-column linear layout.
- [x] Right-align dates with en-dashes (`--`) using `\extracolsep{\fill}`.
- [x] Clean, un-underlined hyperlinks with `[hidelinks]`.
- [x] Strictly sanitize special LaTeX escape characters.
- [x] Enforce Google XYZ/STAR bullet points with no trailing periods.
- [x] Guarantee strict 1-page fit through line budget validation.

