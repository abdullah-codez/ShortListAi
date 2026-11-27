# ShortListAI 🎯

> **AI-Powered ATS Resume Tailoring & Interactive Studio**  
> Tailor your real experience to any job description into an ATS-friendly, recruiter-ready resume in seconds. Built on the gold-standard guidelines of [r/EngineeringResumes](https://old.reddit.com/r/EngineeringResumes/wiki/index).

![ShortListAI](frontend/public/images/shortlisted-hero.jpg)

---

## 🚀 Key Highlights

* **Experience-Grounded AI**: Never hallucinates jobs or qualifications. Tailors only from your actual background.
* **Deterministic AST Architecture**: Zero direct LLM-to-LaTeX prompts. Generates a typed Abstract Syntax Tree (AST), ensuring zero syntax errors or broken compilations.
* **Dual Tailoring Strategies**:
  * **Moderate**: Natural keyword alignment, active verbs, and non-destructive `[X%]` placeholders.
  * **Aggressive**: Maximum ATS keyword coverage with adjacent skill mapping and interview prep notes.
* **Live Interactive Studio**:
  * Side-by-side structured form editor and live multi-page PDF preview.
  * Reorder sections, add custom sections, edit any bullet point with live re-rendering.
  * Hyperlink support for projects and clickable links.
* **On-Premise LaTeX Compilation**: Embedded standalone compiler (**Tectonic**) compiles clean, ATS-scannable PDFs locally.

---

## 🛠 Tech Stack

### Frontend
* **React 18** with **TypeScript** and **Vite**
* **Tailwind CSS** (Custom Chess.com-inspired dark tactile theme)
* **Lucide React** icons

### Backend
* **Python 3.10+ / FastAPI**
* **Multi-Agent Pipeline**:
  * Agent 1: Resume Parser (PDF/DOCX $\rightarrow$ `ResumeAST`)
  * Agent 2: Job Description Semantic Analyzer
  * Agent 3: Gap Analysis & Relevance Strategist
  * Agent 4: Google XYZ & Action-Verb Bullet Rewriter
  * Agent 5: Deterministic ATS & `r/EngineeringResumes` Rule Linter
* **Tectonic & Jinja2**: Deterministic LaTeX compilation
* **DeepSeek LLM Gateway**: DeepSeek-V4.1-Flash / V4-Pro with deterministic fallback
* **Supabase persistence**: sessions, quota, jobs and feedback (`backend/db/schema.sql`)

---

## 🏁 Quick Start

### 1. Prerequisites
* Python 3.10+
* Node.js 18+ & npm

### 2. Backend Setup
```bash
# Clone the repository
git clone https://github.com/abdullah-codez/ShortListAi.git
cd ShortListAi

# Create virtual environment
python -m venv venv
# Windows:
.\venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

# Install dependencies
pip install -r backend/requirements.txt

# Configure environment variables
cp .env.example .env
# Edit .env: DEEPSEEK_API_KEY, plus SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY for persistence

# Start backend server
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```

### 3. Frontend Setup
```bash
# In a separate terminal
cd frontend
npm install
npm run dev
```

Visit `http://localhost:5173` to start tailoring resumes!

---

## 📖 Documentation

* [OVERVIEW.md](OVERVIEW.md) — Comprehensive technical architecture, agent workflows, and data flow.
* [GUIDELINES.md](GUIDELINES.md) — ATS formatting standards and `r/EngineeringResumes` rules.
* [MANUAL_TEST.md](MANUAL_TEST.md) — Verification suite and end-to-end testing scenarios.

---

## 📄 License
MIT License.

