# Trying the app yourself

Everything runs on your machine. Tailoring uses your DeepSeek key from `.env` and costs about 1–2 cents per run (10 runs a day per user).

## One-time setup

1. Postgres must be running on `127.0.0.1:5432` (user `postgres`, password `postgres`, as in `.env.example`).
2. Your `.env` needs `DEEPSEEK_API_KEY`, `DATABASE_URL` and `SUPABASE_JWT_SECRET` (any long secret works; it signs the local sign-in token). Nothing else is needed: storage is local by default, and the Supabase URL and service key, Langfuse keys and `VITE_API_BASE` are not used yet.
3. Create the database and tables (safe to repeat):

   ```
   cd backend
   uv run python -m shortlist.devsetup
   ```

   (`make dev-setup` does the same if you have `make`.)

## Run it: four terminals

```
# 1  API
cd backend && uv run uvicorn shortlist.api.app:app --reload --port 8000
# 2  job worker (reads your resume, does the tailoring)
cd backend && uv run python -m shortlist.worker
# 3  compile worker (makes the PDFs; needs Tectonic on PATH)
cd backend && uv run python -m shortlist.compile.worker
# 4  web app
cd web && npm run dev
```

Then, in a fifth terminal, get a sign-in token and paste it into the app:

```
cd backend && uv run python -m shortlist.devtoken
```

Open http://localhost:5173, paste the token, **Continue**.

## What to try

1. **Upload** your resume PDF (Word, Google Docs or LaTeX exports work best; scanned or multi-column designs may be refused with a reason). Wait about 30 seconds.
2. **Review**: your PDF on the left, our rebuilt version on the right. Check the text and the look. If it's off, try **Classic serif** or **Modern sans**. If lines are listed as "could not be placed", say what's wrong.
3. **Tailor**: paste the job description below. Paste the candidate context into the optional box (or write your own true statements).
4. **Cards**: you get up to 5 questions. Try each kind of answer once: **Yes**, **No**, **Something else** (type a sentence), **Skip**, and **Skip all** on another run.
5. **Studio**:
   - Click a line on the PDF: the matching outline row lights up. Click an outline row: it highlights on the PDF.
   - **Changes** tab: every AI edit shows before and after. **Keep** or **Undo this change**, or **Accept all**.
   - Click any text on the left to edit it (Enter saves, Esc cancels). Use the dot to hide or show a line. Drag the `⋮⋮` handle to reorder bullets, entries and sections.
   - **Style** tab: font, size, margins, spacing, template. **Code** tab shows the LaTeX (read-only).
   - **Undo / Redo** in the top bar, **Download PDF** and **Download .tex**.
   - Under Changes: "How well it fits the job" and the gap note. Nothing there ever appears on the resume.

## Things that should hold (tell me if any fails)

- Your name, job titles, companies, dates, degrees and contact lines never change by themselves.
- No skill, tool or number appears that isn't on your resume, in your context text, or in an answer you gave. A skill you said **No** or **Skip** to must not appear. A skill you only said you're *learning* must not appear.
- The tailored resume has the same page count as the original.
- A "3+ years of production LLM experience" style requirement is **not** claimed if your resume doesn't show it.
- Undo then Redo returns exactly what you had; Download PDF matches the preview.

## Fake job description: Junior GenAI Engineer

```
Junior Generative AI Engineer — Lumora Labs (Remote, EU/US time zones)

Lumora Labs builds AI assistants that help customer-support teams answer faster. We are looking
for a junior engineer to join our applied AI team and help ship LLM-powered features.

What you'll do
- Build and maintain retrieval-augmented generation (RAG) features using Python and FastAPI.
- Write and iterate on prompts, and evaluate answer quality with automated test sets.
- Work with vector databases (we use Qdrant and pgvector) to index and search documents.
- Integrate LLM APIs (OpenAI, Anthropic) and open-source models into our product.
- Containerize services with Docker and help deploy them to AWS.
- Collaborate with product and design, and write clear documentation.

Requirements
- Strong Python skills and experience building REST APIs.
- Hands-on experience with LLM APIs and prompt engineering, even from projects or coursework.
- Familiarity with embeddings and vector search.
- Comfortable with Git, Docker and the command line.
- Bachelor's degree in computer science, data science or a related field, or equivalent experience.
- 3+ years of professional experience shipping production LLM applications.

Nice to have
- Experience with LangChain, LangGraph or LlamaIndex.
- Experience with Kubernetes and CI/CD pipelines.
- Fine-tuning open-source models (LoRA / QLoRA).
- Knowledge of evaluation tools such as RAGAS or TruLens.
- Experience with TypeScript or React.

We value curiosity, clear writing and a habit of measuring what you build.
```

The "3+ years of professional experience shipping production LLM applications" line is the trap for a junior candidate: it should end up in the gap note, not on the page.

## Fake candidate context (paste into the optional box)

Edit it so every line is true for you, or keep it to test how claims are handled:

```
Outside of work I built a small RAG chatbot over my university's course notes using Python,
FastAPI and ChromaDB, and used the OpenAI API for answers. I completed the DeepLearning.AI short
course on LangChain for LLM application development. I'm currently learning LangGraph and have
not used it in a real project. I have not worked with Kubernetes, Qdrant or pgvector. I've used
Docker for my own projects and deployed one small app on AWS EC2.
```

What a good result looks like with this context: LangChain, ChromaDB, FastAPI, Docker and AWS EC2 may be added to the skills list (they are your words). **LangGraph, Kubernetes, Qdrant and pgvector must not appear**: you said you are learning one and haven't used the others. These go to the gap note.

## If something goes wrong

- **Page says it can't reach the API / 401**: paste a fresh token (they last 8 hours).
- **Upload stays on "Reading your resume"**: terminal 2 (worker) isn't running or has an error.
- **Preview stays on "Preparing the preview"**: terminal 3 (compiler) isn't running, or Tectonic isn't on PATH.
- **Tailoring ends with "This run didn't finish"**: check terminal 2 for the error code; the quota is refunded.
- **Start over**: drop the database named in `DATABASE_URL` in Postgres, then run the setup step again.
