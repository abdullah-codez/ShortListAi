# ShortListAI — Multi-Agent ATS Resume Builder

> **Transform any raw resume into a recruiter-ready, ATS-optimized engineering resume in seconds.**  
> Built strictly around the gold-standard principles of the [r/EngineeringResumes](https://old.reddit.com/r/EngineeringResumes/wiki/index) hiring community and modern Applicant Tracking Systems.

---

## 📌 Executive Summary

**ShortListAI** is a full-stack, AI-orchestrated resume intelligence platform that bridges the gap between candidate experience and job descriptions. Instead of relying on brittle, direct LLM-to-LaTeX prompts that hallucinate facts or break formatting, ShortListAI employs a **deterministic, multi-agent pipeline centered around an Abstract Syntax Tree (AST)**.

The platform extracts candidate information, analyzes the target job description, optimizes bullet points using proven engineering formulas (STAR and Google XYZ), enforces strict ATS formatting rules, and compiles pixel-perfect PDFs using an embedded, standalone LaTeX compiler (**Tectonic**). Candidates then refine their resume in a **Live Interactive Studio** featuring a side-by-side structured form editor and real-time PDF preview.

---

## 🎯 Core Value Propositions & Anti-Patterns Solved

| Common AI Resume Flaws | How ShortListAI Solves It |
|---|---|
| **Hallucinated Skills & Roles** | Strict grounded parsing. Skills are only extracted from verified background or adjacent technologies explicitly selected by the user. |
| **Arbitrary Content Deletion** | **100% Content Preservation**. The engine never drops or truncates projects, jobs, or sections to force a 1-page fit. |
| **Broken LaTeX Code** | **Zero LLM-generated LaTeX**. The LLM produces clean JSON AST models; rendering is 100% deterministic via Jinja2 templates and local Tectonic compilation. |
| **Parsing Rejection by ATS** | Strict single-column hierarchy, standard headings, no tables/graphics/multi-column columns, and ATS glyph mapping (`glyphtounicode`). |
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
  - Maximizes ATS filter pass rates while generating explicit interview-preparation notes.

### 4. Interactive Live Studio & Form Editor
- **Split-Screen Studio**: Left pane form editor + right pane live PDF rendering.
- **Full Section Control**: Reorder any section, job, project, or bullet point up and down with instant feedback.
- **Dynamic Section Support**:
  - Contact Information (email, phone, location, LinkedIn, GitHub, portfolio, clearances).
  - Professional Summary (toggleable).
  - Work Experience & Job Subheadings.
  - Technical Skills (categorized or linear).
  - Projects (technologies, live links, date ranges).
  - Education (degrees, GPA, coursework).
  - Certifications (side-by-side title and issuing body formatting).
  - Publications, Awards & Achievements, Leadership & Volunteering.
  - Custom Sections (add any user-defined section with clean formatting).
- **Independent Scroll & Zoom Controls**: Right-side preview container scrolls independently with responsive zoom (60% to 160%).
- **Live Re-Rendering**: Automatic recompile on edit or manual click with instant high-resolution page bitmaps rendered via `pypdfium2`.
- **One-Click Exports**: Direct download of compiled ATS-compliant **PDF** and raw **LaTeX (.tex)** source.

### 5. Automated Deterministic Quality Linter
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
│  OpenRouter      │               │ COMPILER         │
│  (Nemotron)      │               │ Jinja2 Templates │
│  Groq (Failover) │               │ Standalone       │
│  OpenAI / Gemini │               │ Tectonic Engine  │
└──────────────────┘               └──────────────────┘
```

### Frontend
- **Framework**: [React 18](https://react.dev/) with [TypeScript](https://www.typescriptlang.org/)
- **Bundler & Dev Server**: [Vite 5](https://vitejs.dev/)
- **Styling**: [Tailwind CSS](https://tailwindcss.com/) with a dark, high-contrast palette (`#1b1a17`, `#21201d`, `#81b64c`)
- **Icons**: [Lucide React](https://lucide.dev/)
- **State & Live Updates**: Real-time WebSocket connection for background job status + reactive state synchronization

### Backend
- **Framework**: [FastAPI](https://fastapi.tiangolo.com/) (Asynchronous Python 3.10+)
- **Data Validation & Schemas**: [Pydantic v2](https://docs.pydantic.dev/)
- **Document Extractors**: `pypdf`, `pdfplumber`, `docx2txt`
- **PDF Page Engine**: `pypdfium2` (PDFium rendering engine for high-DPI page-to-image previews)
- **LaTeX Engine**: Embedded [Tectonic](https://tectonic-typesetting.github.io/) standalone binary (Rust-based XeTeX with auto-package caching) with fallback to system `pdflatex`
- **Templating**: [Jinja2](https://jinja.palletsprojects.com/)

### LLM Orchestration & Failover
- **Primary Provider**: OpenRouter (`nvidia/nemotron-3.5-lightning:free` / `nvidia/nemotron-3-ultra-550b-a55b:free`)
- **Secondary Failover**: Groq (`qwen/qwen3.8-27b`, `openai/gpt-oss-120b`, `llama-3.3-70b-versatile`)
- **Safety Mechanisms**:
  - Automatic exponential backoff and rate-limit regex parsing.
  - Per-request output token capping (`max_tokens=900`) to prevent OTPM admission rejection.
  - Request pacing delays between pipeline stages to eliminate concurrency spikes.

### Storage & Database
- **Local Storage**: Job outputs, PDFs, `.tex` files, and rendered PNG page previews saved under `storage/outputs/<job_id>/`.
- **Database**: In-memory database with pluggable [Supabase](https://supabase.com/) client support for session tracking, generation limits, and feedback storage.

---

## 🏗️ High-Level Architecture & Flow

```mermaid
flowchart TD
    User([User Ingestion]) -->|Upload Resume + Paste Job Description| API[FastAPI /jobs Endpoint]
    API --> Pipeline[Multi-Agent Pipeline]

    subgraph Analysis & Transformation
        Pipeline --> A1[Agent 1: Parser]
        Pipeline --> A2[Agent 2: JD Analyzer]
        A1 -->|Structured ResumeAST| A3[Agent 3: Strategist]
        A2 -->|Keywords & Target Skills| A3
        A3 -->|Relevance-Ranked AST| A4[Agent 4: Bullet Rewriter]
        A4 -->|STAR/XYZ Formatted Bullets| A5[Agent 5: ATS Linter]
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
   Passes sanitized AST to Jinja2, escaping all special characters (`&`, `%`, `$`, `#`, `_`, `{`, `}`) and assembling a single-column LaTeX document.
7. **On-Premise PDF Compilation**:
   Tectonic executes locally to produce an artifact PDF without external LaTeX web service dependencies.
8. **Live Studio Interactive Loop**:
   The user customizes their resume in real time. Each change re-renders the document and updates the preview instantly.

---

## 📁 Repository Directory Structure

```
ATS_Resume/
├── backend/
│   ├── agents/                   # Multi-agent AI logic
│   │   ├── agent1_parser.py      # Extracts resume into AST
│   │   ├── agent2_jd_analyzer.py # Parses job requirements
│   │   ├── agent3_strategist.py  # Relevance ranking & gap analysis
│   │   ├── agent4_rewriter.py    # Bullet rewriting (STAR / XYZ)
│   │   ├── agent5_linter.py      # Deterministic quality & grammar rules
│   │   └── llm_client.py         # Multi-provider client with auto-failover
│   ├── bin/
│   │   └── tectonic.exe          # Standalone on-premise LaTeX compiler
│   ├── db/
│   │   └── supabase_client.py    # Session management & feedback storage
│   ├── renderer/
│   │   ├── latex_escaper.py      # Deep AST LaTeX sanitizer
│   │   ├── latex_renderer.py     # Tectonic & pdflatex compiler wrapper
│   │   ├── page_budget.py        # 1-to-2 page length budget manager
│   │   └── templates/
│   │       └── resume.tex.j2     # Master Jinja2 LaTeX template
│   ├── schemas/
│   │   ├── job.py                # Job lifecycle & pipeline schemas
│   │   └── resume.py             # ResumeAST data contract
│   ├── config.py                 # Environment settings & directory paths
│   ├── main.py                   # FastAPI REST routes & WebSockets
│   └── pipeline.py               # Asynchronous pipeline orchestrator
├── frontend/
│   ├── public/                   # Static assets, logos, and favicons
│   │   ├── app-icon.png          # High-resolution brand emblem
│   │   └── favicon.ico           # Multi-resolution browser favicon
│   ├── src/
│   │   ├── components/wizard/
│   │   │   ├── FeedbackGate.tsx  # Daily generation quota & feedback form
│   │   │   ├── ResumeEditor.tsx  # Dynamic form editor with drag/arrow ordering
│   │   │   ├── ResumePreview.tsx # Live multi-page PDF preview & zoom engine
│   │   │   ├── StepResult.tsx    # Split-screen studio container
│   │   │   └── StepStretch.tsx   # Tailoring intensity strategy selector
│   │   ├── lib/
│   │   │   └── api.ts            # Client API bindings & TypeScript types
│   │   ├── App.tsx               # Main application controller
│   │   ├── index.css             # Tailwind & tactile component styling
│   │   └── main.tsx              # React application entry point
│   ├── index.html                # HTML entry point with favicon links
│   ├── package.json              # Frontend dependencies
│   ├── tsconfig.json             # TypeScript compiler settings
│   └── vite.config.ts            # Vite configuration
├── storage/                      # Local filesystem storage
│   ├── outputs/                  # Compiled PDFs, .tex files, and page PNGs
│   ├── temp/                     # Ephemeral extraction scratch space
│   └── uploads/                  # Raw user-uploaded resume documents
├── GUIDELINES.md                 # r/EngineeringResumes knowledge base & rules
├── MANUAL_TEST.md                # Verification test plans and scenarios
└── OVERVIEW.md                   # System documentation & architectural reference
```

---

## 🚀 Running the Project Locally

### Prerequisites
- **Python**: Version 3.10 or higher
- **Node.js**: Version 18 or higher (with npm)
- **API Keys**: At least one LLM key (OpenRouter, Groq, or OpenAI)

### 1. Environment Configuration
Create a `.env` file in the project root:
```env
OPENROUTER_API_KEY=your_openrouter_key_here
OPENROUTER_MODEL=nvidia/nemotron-3.5-lightning:free

# Optional failover keys
GROQ_API_KEY=your_groq_key_here
OPENAI_API_KEY=your_openai_key_here

# Daily usage limit
BETA_MAX_GENERATIONS=2
```

### 2. Backend Setup
```bash
# Install Python dependencies
pip install -r requirements.txt

# Start FastAPI server
uvicorn backend.main:app --reload --port 8000
```
The API documentation will be available at `http://localhost:8000/docs`.

### 3. Frontend Setup
```bash
# Navigate to frontend directory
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

