# ShortListAI — Multi-Agent ATS Resume Builder

> **Transform any raw resume into a recruiter-ready, ATS-optimized engineering resume in seconds.**  
> Built strictly around the gold-standard principles of the [r/EngineeringResumes](https://old.reddit.com/r/EngineeringResumes/wiki/index) hiring community and modern Applicant Tracking Systems.

---

## 📌 Executive Summary

**ShortListAI** is a full-stack, AI-orchestrated resume intelligence platform that bridges the gap between candidate experience and job descriptions. Instead of relying on brittle, direct LLM-to-LaTeX prompts that hallucinate qualifications or produce broken code, ShortListAI employs a **deterministic, multi-agent pipeline centered around an Abstract Syntax Tree (AST)**.

The platform extracts candidate information, analyzes the target job description, optimizes bullet points using proven engineering formulas (STAR and Google XYZ), enforces strict ATS formatting rules, and compiles pixel-perfect PDFs using an embedded, standalone LaTeX compiler (**Tectonic**). Candidates then inspect and refine their tailored resume in a **Live Interactive Studio** featuring a side-by-side structured form editor and real-time PDF preview.

---

## 🎯 Core Value Propositions & Anti-Patterns Solved

| Common AI Resume Flaws | How ShortListAI Solves It |
|---|---|
| **Hallucinated Skills & Roles** | **Strict Grounded Parsing**. Skills are only extracted from verified background or adjacent technologies explicitly selected by the user. |
| **Arbitrary Content Deletion** | **100% Content Preservation**. The engine never drops or truncates projects, jobs, or sections to force a 1-page fit. |
| **Broken LaTeX Code** | **Zero LLM-Generated LaTeX**. LLMs only produce structured JSON AST models; rendering is 100% deterministic via Jinja2 templates and local Tectonic compilation. |
| **Parsing Rejection by ATS** | Strict single-column hierarchy, standard headings, no tables/graphics/multi-column layouts, and ATS glyph mapping (`glyphtounicode`). |
| **Dead Project Titles** | **Interactive Hyperlinks**. Project titles automatically become clickable links in the compiled PDF and `.tex` source when a repository or demo link is provided. |
| **Clunky Download-Only UX** | **Live Interactive Studio** with instant split-screen editing, drag/arrow section reordering, live multi-page PDF preview, and independent scrolling. |

---

## 🌟 Key Features

### 1. Multi-Format Resume Ingestion
- Upload resumes in **PDF**, **DOCX**, or **TXT** format.
- Multi-tier text extraction combining `pdfplumber`, `pypdf`, and fallback layout-aware parsers.
- Normalizes disparate resume layouts into a strongly-typed `ResumeAST`.

### 2. Job Description Keyword Analysis
- Extracts hard skills, framework requirements, core competencies, and domain seniority.
- Identifies missing keywords and generates targeted relevance scores for each candidate project and work experience.

### 3. Dual-Level Tailoring Strategy
- **Moderate (Recommended)**:
  - Aligns keywords naturally with the job description.
  - Upgrades passive verbs to strong action verbs (e.g., *"Helped build"* → *"Architected"*).
  - Flags missing metrics with non-destructive `[X%]` placeholders for candidate review.
- **Aggressive (Maximum Keyword Match)**:
  - Includes closely related adjacent technologies (e.g., Kubernetes if Docker experience exists).
  - Maximizes ATS filter pass rates while generating strategic interview-preparation notes.

### 4. Interactive Live Studio & Form Editor
- **Split-Screen Studio**: Left pane form editor + right pane live PDF rendering with toggleable Split, Editor-only, and Preview-only view modes.
- **Full Section Control**: Reorder any section, job, project, or bullet point up and down with instant feedback.
- **Dynamic Section Support**:
  - Contact Information (email, phone, location, LinkedIn, GitHub, portfolio, clearances).
  - Professional Summary (toggleable).
  - Work Experience & Job Subheadings.
  - Technical Skills (categorized or linear).
  - Projects (technologies, live links, date ranges, and clickable title hyperlinks).
  - Education (degrees, GPA, coursework).
  - Certifications (side-by-side title and issuing body formatting).
  - Publications, Awards & Achievements, Leadership & Volunteering.
  - Custom Sections (add any user-defined section with clean formatting).
- **Independent Scroll & Zoom Controls**: Right-side preview container scrolls independently with responsive zoom (60% to 160%).
- **Live Re-Rendering**: Automatic debounced recompile on edit or manual click with instant high-resolution page bitmaps rendered via `pypdfium2`.
- **One-Click Exports**: Direct download of compiled ATS-compliant **PDF** and raw **LaTeX (.tex)** source.

### 5. Strategic Tailoring Insights & Action Items
- Distinct high-priority callout banner directly within the studio.
- Summarizes role-aligned skills injected during Aggressive mode with discrete **Interview Prep** tags.
- Highlights unquantified bullets with **`[X%]`** placeholders to prompt candidates to enter real impact metrics before exporting.

### 6. Automated Deterministic Quality Linter
- **Active Verb Enforcement**: Replaces weak verbs with high-impact engineering verbs.
- **Grammar & Cleanliness**: Strips trailing periods from bullet lists, removes personal pronouns (*I, my, we*), and normalizes technology spelling (e.g., *React.js*, *Node.js*, *PostgreSQL*).
- **ATS Scoring**: Real-time evaluation score reflecting parsing readiness and bullet strength.

---

## 🛠️ Complete Tech Stack

```
┌────────────────────────────────────────────────────────┐
│                   FRONTEND (CLIENT)                    │
│  React 18  •  TypeScript  •  Vite  •  Tailwind CSS     │
│  Lucide Icons  •  Tactile 3D UI (Chess.com-inspired)   │
└──────────────────────────┬─────────────────────────────┘
                           │ HTTP / REST & WebSockets
┌──────────────────────────▼─────────────────────────────┐
│                   BACKEND (API ENGINE)                 │
│  FastAPI (Python 3.10+)  •  Pydantic v2 (Validation)   │
│  Asyncio Task Workers    •  pypdfium2 (PDF Renderer)   │
└──────────────────────────┬─────────────────────────────┘
                           │
         ┌─────────────────┴─────────────────┐
         ▼                                   ▼
┌──────────────────┐               ┌──────────────────┐
│  AI ORCHESTRATOR │               │ DETERMINISTIC    │
│  DeepSeek API    │               │ COMPILER         │
│  V4.1-Flash      │               │ Jinja2 Templates │
│  V4-Pro          │               │ Standalone       │
│  + Det. Fallback │               │ Tectonic Engine  │
└──────────────────┘               └──────────────────┘
```

### Frontend
- **Framework**: [React 18](https://react.dev/) with [TypeScript](https://www.typescriptlang.org/)
- **Bundler & Dev Server**: [Vite 5](https://vitejs.dev/)
- **Styling**: [Tailwind CSS](https://tailwindcss.com/) with a tactile Chess.com-inspired dark aesthetic (`#1b1a17` canvas, `#262522` panels, `#21201d` cards, `#81b64c` green accents with 3D drop-shadows)
- **Icons**: [Lucide React](https://lucide.dev/)
- **Progress Animation**: Two-phase engaging loader (smooth fast-start to 75% in 5.5s, asymptotic crawl to 94%, glowing progress head, and track shimmer sweep)
- **State & Live Updates**: Real-time WebSocket connection for background job status with fallback polling

### Backend
- **Framework**: [FastAPI](https://fastapi.tiangolo.com/) (Asynchronous Python 3.10+)
- **Data Validation & Schemas**: [Pydantic v2](https://docs.pydantic.dev/)
- **Document Extractors**: `pypdf`, `pdfplumber`, `docx2txt`
- **PDF Page Engine**: `pypdfium2` (PDFium rendering engine for high-DPI page-to-image previews)
- **LaTeX Engine**: Embedded [Tectonic](https://tectonic-typesetting.github.io/) standalone binary (Rust-based XeTeX with auto-package caching) with fallback to system `pdflatex`
- **Templating**: [Jinja2](https://jinja.palletsprojects.com/)

### LLM Orchestration & Failover
- **Provider**: DeepSeek only (OpenAI-compatible API at `https://api.deepseek.com`, called via the `openai` SDK).
  - **Fast tier** `deepseek-flash` (DeepSeek-V4.1-Flash): JD analysis, candidate profile, resume writing.
  - **Pro tier** `deepseek-v4-pro` (DeepSeek-V4-Pro): gap analysis / tailoring strategy.
  - Both overridable via `DEEPSEEK_FAST_MODEL` / `DEEPSEEK_PRO_MODEL`; thinking mode off unless `DEEPSEEK_THINKING=true`.
- **Deterministic Fallback Engine**: regex and rule-based fallback when no key is set or a call fails.
- **Safety Mechanisms**:
  - JSON mode (`response_format: json_object`) plus tolerant JSON extraction.
  - One retry on rate limits, timeouts, connection errors and unparseable output.
  - Inter-call pacing delay (`0.2s`).

### Storage & Database
- **Local Storage**: Job outputs, PDFs, `.tex` files, and rendered PNG page previews saved under `storage/outputs/<job_id>/`.
- **Database**: Hosted [Supabase](https://supabase.com/) (Postgres) persists sessions, the daily quota (atomic `adjust_generation_count` RPC), resume jobs and feedback. Create the tables with `backend/db/schema.sql`. Without credentials the service falls back to in-memory storage (lost on restart).
- **Output files** are a cache: if `storage/outputs/<job_id>/` is missing (e.g. a new container), the PDF is rebuilt from the job's stored `final_resume_ast` on download/preview.

---

## 🏗️ High-Level Architecture & Flow

```mermaid
flowchart TD
    User([User Ingestion]) -->|Upload Resume + Paste Job Description| API[FastAPI /jobs Endpoint]
    API --> Pipeline[Multi-Agent Pipeline]

    subgraph Concurrent Ingestion & Deep Analysis
        Pipeline -->|asyncio.gather| A1[Agent 1: JD Intelligence Agent<br/>DeepSeek-V4.1-Flash-1017]
        Pipeline -->|asyncio.gather| A2[Agent 2: Candidate 360° Profile Agent<br/>DeepSeek-V4.1-Flash-1017]
    end

    subgraph Strategic Reasoning & Writing
        A1 -->|JD Intelligence Tree JSON| A3[Agent 3: Gap Analysis & Strategy Agent<br/>DeepSeek-V4-Pro-0813 Reasoning Model]
        A2 -->|Candidate 360° Profile JSON| A3
        A3 -->|Actionable Implementation Plan JSON| A4[Agent 4: Resume Writing Agent<br/>DeepSeek-V4.1-Flash-1017]
        A1 -.->|JD Terminology & Requirements| A4
        A2 -.->|Grounded Candidate Evidence| A4
        A4 -->|Validated Complete ResumeAST| A5[Agent 5: ATS Linter<br/>Deterministic Rule Engine]
        A5 -->|Cleaned AST + Quality Score| PB[Page Budget Enforcer]
    end

    subgraph Deterministic Compilation
        PB --> Escaper[LaTeX Escaper]
        Escaper --> Jinja[Jinja2 LaTeX Template]
        Jinja --> Tex[resume.tex]
        Tex --> Tectonic[Tectonic Standalone Engine]
        Tectonic --> PDF[resume.pdf]
        PDF --> PDFium[pypdfium2 Multi-Page Renderer]
        PDFium --> PNGs[High-Res Page Bitmaps]
    end

    subgraph Interactive Studio
        PNGs --> UI[Split-Screen React Studio]
        PDF --> UI
        UI -->|Live Edits| ASTUpdate[API: /jobs/:id/ast]
        ASTUpdate --> Escaper
    end
```

---

## 🤖 Agent Architecture & Fixed-Call Economics

The pipeline executes through **4 specialized upstream LLM agents** followed by a **100% deterministic downstream verification and compilation engine**. 

To guarantee predictable latency, strict cost bounds, and zero token starvation, the architecture enforces **exactly 4 LLM API calls per resume generation** regardless of resume length, complexity, or number of jobs/projects:

| Agent | File | Assigned Model | Primary Purpose | API Calls |
| :--- | :--- | :--- | :--- | :---: |
| **Agent 1: JD Intelligence** | `agent1_jd_intelligence.py` | `DeepSeek-V4.1-Flash-1017` | Extracts hierarchical job requirements, technical domains, mandatory vs. preferred skills, explicit vs. implied competencies, and seniority expectations. | **Exactly 1 Call** |
| **Agent 2: Candidate 360° Profile** | `agent2_candidate_profile.py` | `DeepSeek-V4.1-Flash-1017` | Multi-tier text extraction (PDF/DOCX/TXT), deep sentence-level decomposition (action, object, technologies, purpose, domain, metrics), and verified skill-evidence mapping. | **Exactly 1 Call** |
| **Agent 3: Gap Analysis & Strategy** | `agent3_gap_analysis.py` | `DeepSeek-V4-Pro-0813` | Deep technical reasoning comparing JD requirements vs. candidate evidence. Synthesizes rephrasing strategy, adjacent skills (Aggressive mode only), [X%] placeholders, and actionable implementation plan. **Does not write resume bullets.** | **Exactly 1 Call** |
| **Agent 4: Resume Writer** | `agent4_resume_writer.py` | `DeepSeek-V4.1-Flash-1017` | Executes the Agent 3 implementation plan in a single unified synthesis. Writes professional summary, active Google XYZ bullets, technical skills taxonomy, and produces complete, validated `ResumeAST`. | **Exactly 1 Call** |
| **Agent 5: ATS Linter** | `agent5_linter.py` | *Deterministic Python Engine* | Enforces strict r/EngineeringResumes rules, purges forbidden soft skills/IDEs, standardizes technology spellings, strips trailing periods/pronouns, and computes ATS score. | **0 Calls** |
| **Page Budget Engine** | `page_budget.py` | *Deterministic Math* | Line-height estimation and vertical budget enforcement (1 page for <10 YoE, 2 pages for 10+ YoE). | **0 Calls** |
| **LaTeX Renderer** | `latex_renderer.py` | *Tectonic Standalone Binary* | Escapes special characters, renders via Jinja2 template (`resume.tex.j2`), and compiles to PDF via local Tectonic binary. | **0 Calls** |

### Execution Concurrency & Call Invariance

```
Total LLM API Calls = Exactly 4 per generation (Constant O(1))
```

* **Parallel Concurrent Stage**: Agent 1 and Agent 2 execute simultaneously via `asyncio.gather()`, cutting initial ingestion latency in half.
* **Sequential Reasoning Stage**: Agent 3 consumes the outputs of Agents 1 & 2 to generate the strategy plan.
* **Unified Writing Stage**: Agent 4 writes the entire resume AST in one comprehensive call (replacing legacy per-job and per-project looping).
* **Deterministic Downstream Stage**: Agents 5, Page Budget, and LaTeX Compiler execute 100% on-premise without external network or LLM dependencies.

> [!IMPORTANT]
> The number of jobs, projects, or bullet points does **not** alter the total API call count. Every generation is strictly 4 calls.

---

## 🔄 End-to-End Execution Stages

1. **Ingestion & AST Construction**:
   Candidate text from PDF/DOCX is parsed into strongly typed models (`ContactInfo`, `ExperienceEntry`, `ProjectEntry`, `SkillsSection`, etc.).
2. **Job Description Extraction**:
   Target skills, qualifications, and domain keywords are identified and categorized.
3. **Strategic Gap Analysis**:
   Matches candidate experience with job demands, assigning relevance scores and determining bullet priorities.
4. **Impact Rewriting**:
   Transforms passive bullets into active, metrics-focused achievements using the **Google XYZ formula** (*"Accomplished [X], as measured by [Y], by doing [Z]"*).
5. **Quality & ATS Linting**:
   Applies deterministic formatting rules (verifying action verbs, removing pronouns, fixing technology capitalization, eliminating trailing periods).
6. **Deterministic LaTeX Rendering**:
   Passes sanitized AST to Jinja2, escaping all special characters (`&`, `%`, `$`, `#`, `_`, `{`, `}`) and assembling a single-column LaTeX document with clickable project hyperlinks.
7. **On-Premise PDF Compilation**:
   Tectonic executes locally to produce an artifact PDF without external LaTeX web service dependencies.
8. **Live Studio Interactive Loop**:
   The user customizes their resume in real time. Each change re-renders the document and updates the preview instantly.

---

## 📁 Repository Directory Structure

```
ShortListAi/
├── backend/
│   ├── agents/                   # Multi-agent AI logic
│   │   ├── agent1_parser.py      # Extracts resume into AST
│   │   ├── agent2_jd_analyzer.py # Parses job requirements
│   │   ├── agent3_strategist.py  # Relevance ranking & gap analysis
│   │   ├── agent4_rewriter.py    # Bullet rewriting (STAR / XYZ)
│   │   ├── agent5_linter.py      # Deterministic quality & grammar rules
│   │   └── llm_client.py         # Multi-provider client with auto-failover
│   ├── bin/                      # Auto-downloaded compiler binaries (ignored in git)
│   ├── db/
│   │   └── supabase_client.py    # Session management & feedback storage
│   ├── renderer/
│   │   ├── latex_escaper.py      # Deep AST LaTeX sanitizer & URL escaper
│   │   ├── latex_renderer.py     # Tectonic & pdflatex compiler wrapper
│   │   ├── page_budget.py        # 1-to-2 page length budget manager
│   │   └── templates/
│   │       └── resume.tex.j2     # Master Jinja2 LaTeX template with \href links
│   ├── schemas/
│   │   ├── jd.py                 # Job description analysis models
│   │   ├── job.py                # Job lifecycle & pipeline schemas
│   │   └── resume.py             # ResumeAST data contract
│   ├── config.py                 # Environment settings & directory paths
│   ├── main.py                   # FastAPI REST routes & WebSockets
│   ├── pipeline.py               # Asynchronous pipeline orchestrator
│   └── requirements.txt          # Python dependencies
├── frontend/
│   ├── public/                   # Static assets, logos, and favicons
│   │   ├── app-icon.png          # High-resolution brand emblem
│   │   ├── favicon.ico           # Multi-resolution browser favicon
│   │   └── images/
│   │       └── shortlisted-hero.jpg # Hero landscape illustration
│   ├── src/
│   │   ├── components/wizard/
│   │   │   ├── FeedbackGate.tsx  # Daily generation quota & feedback form
│   │   │   ├── ResumeEditor.tsx  # Dynamic form editor with drag/arrow ordering
│   │   │   ├── ResumePreview.tsx # Live multi-page PDF preview & zoom engine
│   │   │   ├── StepResult.tsx    # Split-screen studio & insights banner
│   │   │   └── StepStretch.tsx   # Tailoring intensity strategy selector
│   │   ├── lib/
│   │   │   └── api.ts            # Client API bindings & TypeScript types
│   │   ├── App.tsx               # Main application controller
│   │   ├── index.css             # Tailwind & tactile component styling
│   │   └── main.tsx              # React application entry point
│   ├── index.html                # HTML entry point with favicon links
│   ├── package.json              # Frontend dependencies
│   ├── tsconfig.json             # TypeScript compiler settings
│   └── vite.config.ts            # Vite configuration with WebSocket proxy
├── storage/                      # Local filesystem storage
│   ├── outputs/                  # Compiled PDFs, .tex files, and page PNGs
│   ├── temp/                     # Ephemeral extraction scratch space
│   └── uploads/                  # Raw user-uploaded resume documents
├── .env.example                  # Template for environment configuration
├── .gitignore                    # Git exclusion rules
├── ATS.md                        # Applicant Tracking System parsing guidelines
├── GUIDELINES.md                 # r/EngineeringResumes knowledge base & rules
├── MANUAL_TEST.md                # Verification test plans and scenarios
├── README.md                     # GitHub landing page & quickstart
├── TEMPLATE.md                   # LaTeX resume template documentation
└── OVERVIEW.md                   # This comprehensive technical manual
```

---

## 🚀 Running the Project Locally

### Prerequisites
- **Python**: Version 3.10 or higher
- **Node.js**: Version 18 or higher (with npm)
- **API Keys**: A DeepSeek API key (optional Supabase project for persistence)

### 1. Environment Configuration
Copy `.env.example` to `.env` in the project root:
```env
# LLM (DeepSeek only)
DEEPSEEK_API_KEY=your_deepseek_key_here

# Persistence (hosted Supabase; run backend/db/schema.sql first)
SUPABASE_URL=https://your-project-ref.supabase.co
SUPABASE_SERVICE_ROLE_KEY=your_secret_key_here

# Daily usage limit for beta users
BETA_MAX_GENERATIONS=2
```

### 2. Backend Setup
```bash
# Create and activate virtual environment
python -m venv venv
# Windows:
.\venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

# Install Python dependencies
pip install -r backend/requirements.txt

# Start FastAPI server
uvicorn backend.main:app --reload --port 8000
```
The interactive API documentation is available at `http://localhost:8000/docs`.

### 3. Frontend Setup
```bash
# In a separate terminal
cd frontend

# Install dependencies
npm install

# Start Vite dev server
npm run dev
```
Open `http://localhost:5173` in your browser.

---

## 👤 Author & Credits

- **Creator & Lead Developer**: [Muhammad Abdullah Iftikhar](https://www.linkedin.com/in/m-abdullah-iftikhar/)
- **Core Formatting Standards**: Grounded in the [r/EngineeringResumes Community Wiki](https://old.reddit.com/r/EngineeringResumes/wiki/index) and Jake Gutierrez's MIT LaTeX Architecture.

*© 2026 ShortListAI. All Rights Reserved.*
