# Architecture

## Processes

| Process | Entry point | Responsibility | Talks to |
| --- | --- | --- | --- |
| **API** | `shortlist.api.app:app` (FastAPI) | Auth, uploads, run creation, studio mutations, WebSocket progress, exports | Postgres, Storage, job queue, compile queue |
| **Job worker** | `shortlist.worker` | Runs the **ingest** and **tailor** LangGraph graphs; owns all LLM calls | Postgres (queue + checkpoints), Storage, DeepSeek, compile queue |
| **Compile worker** | `shortlist.compile.worker` | Compiles `.tex` → PDF, page PNGs and a layout map. Sandboxed | Storage (write outputs), Postgres (job status) |
| **Web** | `web/` (Vite) | Upload flow, cards, studio | API only |

The API never calls an LLM, and it never runs Tectonic in-process. Both are queued work, so request latency stays flat and a bad `.tex` can't take the API down.

```mermaid
flowchart LR
  W[Web app] -- HTTPS + WS --> A[FastAPI]
  A -- enqueue --> Q[(Postgres: jobs table)]
  Q --> JW[Job worker\ningest + tailor graphs]
  Q --> CW[Compile worker\nTectonic sandbox]
  JW -- ModelPort --> DS[DeepSeek API]
  JW -- enqueue compile --> Q
  JW & CW & A --> DB[(Postgres)]
  JW & CW & A --> S[(Supabase Storage)]
  A -- progress events --> W
```

## Queues

There is one table, `jobs` (see `DATA_MODEL.md`), with `kind ∈ {ingest, tailor, compile, resume_cards}`. `resume_cards` is the delayed job that auto-skips unanswered cards. Workers claim jobs with `SELECT … FOR UPDATE SKIP LOCKED`. Both kinds of worker poll, and use `LISTEN/NOTIFY` to wake early. There is no Redis in v1.

Progress events are rows in `run_events`. The API streams new rows to subscribed WebSockets via `LISTEN/NOTIFY`. A client that connects late replays the existing rows first.

## The three flows

### 1. Ingest (once per uploaded resume)

`POST /v1/resumes` → store PDF → `jobs(kind=ingest)` → the ingest graph runs:

1. Validate the PDF (`SECURITY.md`).
2. Read the page model: chars, lines, rects, links, metadata.
3. Classify the tier.
4. Build the content tree and style spec.
5. Render the replica, then score and calibrate it.
6. Extract facts.
7. Persist.
8. Set the status to `ready`, `needs_review` or `unsupported`.

Details are in `REPLICA_ENGINE.md` and `TAILORING_PIPELINE.md`.

### 2. Tailor (once per JD)

`POST /v1/tailor-runs` → `jobs(kind=tailor)` → the tailor graph runs:

1. JD analysis.
2. Claim map.
3. Cards. This step is an *interrupt*: the graph pauses and the API exposes the cards.
4. Edit ops.
5. Verify.
6. Apply.
7. Compile.
8. Fit check.
9. Gap note.
10. Done.

The output is a new **document version**. Details are in `TAILORING_PIPELINE.md`.

### 3. Studio edit (no AI)

`PATCH /v1/documents/{id}/…` → validate the mutation → create a new document version → enqueue a compile → the browser receives the PDF URL and layout map over WebSocket. This is the hot path, and it makes no model calls.

## Backend package layout

```
backend/src/shortlist/
  docmodel/    models.py (Node, ContentTree, StyleSpec, EditOp, StudioOp), validate.py, apply.py, diff.py
  adapters/    base.py (Adapter protocol), jakes/{template.tex.j2, render.py, parse.py, fingerprint.py},
               generic/{template.tex.j2, render.py, params.py, presets.py, presets/*.yaml} (parses through Jake's parser, D-63)
  replica/     pdfread.py (PageModel), tiering.py, content.py, style.py, fonts.py, score.py, calibrate.py, roles.py
  compile/     tectonic.py, scan.py, layout.py + shortlist-marks.sty (layout map, D-56), shortlist-generic.cls + support.py (support files shipped to every job, D-63), pages.py, worker.py
  tailor/      ingest_graph.py, tailor_graph.py, facts.py, jd.py, claim_map.py, cards.py, edits.py,
               verify.py, fit.py, gapnote.py, profile.py, state.py
  llm/         port.py (ModelPort), deepseek.py, profiles.py, prompts.py (loader), budget.py, cost.py, tracing.py
  rules/       linter.py, rulebook.py (from WRITING_RULES.md), canon.py (canonical spellings)
  store/       db.py, repos/*.py, storage.py, migrate.py, queue.py
  api/         app.py, auth.py, deps.py, errors.py, services.py, schemas.py, export_schema.py,
               routes/{misc,resumes,documents,ws}.py (more routes arrive with their milestones)
  rendering.py render a version and queue its compile (shared by api and worker)
  worker.py    job loop for ingest + tailor
backend/prompts/   <name>.v<N>.md (+ <name>.schema.json generated from Pydantic)
backend/fonts/     font files + fonts.yaml (family → files, licence, metric-compatible-with)
backend/evals/     replica.py, tailor.py, baselines/, reports/
```

**Dependency direction:** `api` → `store`, `docmodel`, `adapters` (D-34: synchronous render/parse for the code pane). `worker` → `tailor` → `llm`, `replica`, `docmodel`, `rules`, `store`. `replica` → `adapters` → `docmodel`. `rules` → `docmodel` (D-43). `rendering` → `adapters`, `docmodel`, `store`; `api` and `worker` import it, so the worker never imports `api`. Tiering lives in `replica/tiering.py`. `docmodel` imports nothing from the project. `compile` imports only `docmodel` types, plus `store` for its job loop and output upload. `shortlist.config` and `shortlist.logs` may be imported by anything except `docmodel`. Nothing imports `api` or `worker`. Enforce this with `import-linter` (M0-T1; the contracts are in `backend/pyproject.toml`). Where a lower layer needs a higher one (e.g. `replica` calibration needs compiles, `replica` roles need a model), the caller (the ingest graph) injects it through a protocol; the lower layer doesn't import it.

**Local Postgres** is plain Postgres 16 (`infra/docker-compose.yml`) with a dev-only Supabase Auth shim mounted as an init script (D-35). The same shim is applied in CI.

## Web layout

```
web/src/
  api/        client.ts, ws.ts, types.gen.ts (generated; never hand-edit)
  flow/       Upload.tsx, ReplicaReview.tsx, JdForm.tsx, Progress.tsx, Cards.tsx
  studio/     Studio.tsx, PdfView.tsx (PDF.js), Overlay.tsx (layout boxes + dnd-kit), InlineEditor.tsx,
              CodePane.tsx (CodeMirror 6), StylePanel.tsx, ChangeList.tsx, GapNote.tsx, TemplatePicker.tsx
  state/      document store (Zustand), server cache (TanStack Query)
  lib/        utils
```

## Technology choices

These are fixed for v1. Changing one needs an entry in `DECISIONS.md`.

| Concern | Choice |
| --- | --- |
| Python | 3.12, `uv`, `ruff`, `mypy` (strict in `docmodel`, `adapters`, `tailor`, `llm`, `rules`), `pytest`, `import-linter` |
| API | FastAPI, Pydantic v2 |
| Graphs | LangGraph with `langgraph-checkpoint-postgres` |
| DB access | `psycopg` 3 (async) with plain SQL in repositories; migrations are SQL files in `supabase/migrations/` |
| PDF reading | `pdfplumber` (chars, lines, rects, links), `pypdfium2` (render pages to PNG) |
| Templates | Jinja2 with custom delimiters so they don't collide with LaTeX braces |
| Compiler | Tectonic (XeTeX engine), `--synctex`, bundled fonts through `fontspec` |
| Images / scoring | `pypdfium2` render, `scikit-image` SSIM, `numpy` |
| LLM SDK | `openai` Python SDK against DeepSeek's OpenAI-compatible endpoint, wrapped by `ModelPort` |
| Tracing | OpenTelemetry → Langfuse |
| Web | React 18, TypeScript, Vite, Tailwind v4 (D-38), `json-schema-to-typescript` for `make types` (D-37), `pdfjs-dist`, `@dnd-kit/core`, CodeMirror 6, TanStack Query, Zustand, Vitest |
| Auth | Supabase Auth JWT, verified in FastAPI (see O-01 in `DECISIONS.md`) |
| Deploy | Docker images per process (`infra/`); host per O-02 in `DECISIONS.md` |
