REVISED.md (repo root) overrides everything below where they conflict. Read it first.

# ShortListAI v2

ShortListAI tailors a job seeker's resume to one job description (JD) at a time. The output keeps the **visual style of the PDF the user uploaded**, and it never contains a claim the user hasn't backed with evidence or confirmed. The output is LaTeX compiled to PDF. Users edit it in a studio: drag to reorder, click to edit, change fonts, and see the code.

This is **v2**, a ground-up rebuild. It shares the GitHub repo with v1 (D-26): `main` is v2. v1 is frozen at tag `v1-final` (branch `v1`) and is reference material only. Commits in `git log` below the "v2 rebuild starts here" commit are v1 history, not this codebase. See `docs/MIGRATION_FROM_V1.md`.

## Read before you build

The specs in `docs/` are the source of truth. Read the one(s) for the area you touch before writing code:

| Area | Spec |
| --- | --- |
| What we build, for whom, v1 scope | `docs/PRODUCT.md` |
| Components, processes, repo layout, data flows | `docs/ARCHITECTURE.md` |
| Content tree, style spec, adapters, edit ops | `docs/DOCUMENT_MODEL.md` |
| PDF → replica (tiers, style extraction, fonts, scoring) | `docs/REPLICA_ENGINE.md` |
| Ingest + tailor graphs, claim map, cards, verifier | `docs/TAILORING_PIPELINE.md` |
| Frontend flow and studio | `docs/STUDIO.md` |
| HTTP + WebSocket contract | `docs/API.md` |
| Database tables and storage | `docs/DATA_MODEL.md` |
| Models, ModelPort, prompts, cost | `docs/LLM.md` |
| Resume writing rulebook (linter spec) | `docs/WRITING_RULES.md` |
| Corpora, evals, milestone gates | `docs/TESTING.md` |
| Sandbox, uploads, PII, secrets | `docs/SECURITY.md` |
| Milestones and task checklist | `docs/ROADMAP.md` |
| Decided choices and open questions | `docs/DECISIONS.md` |
| Terms | `docs/GLOSSARY.md` |

## Do not assume

- If the docs don't specify something, check `docs/DECISIONS.md` (grep the D-ids you need). If it isn't there either, pick the simplest sensible default, log it as a one-to-three-line entry in `DECISIONS.md`, and continue (REVISED.md §10). Ask the user only for: anything touching REVISED.md §1, an irreversible DB schema choice, anything that costs money, or deleting user data.
- If code and a spec disagree, the spec wins. If you believe the spec is wrong, say so and propose an edit to the spec. Don't diverge quietly.
- Never invent model IDs, prices, library APIs or CLI flags. Verify them against current docs, or ask.
- Work happens in roadmap order. Take tasks from `docs/ROADMAP.md` (use `/next-task`). Don't start a later milestone's work early.

## Product invariants (never violate)

1. **No fabrication.** Every claim written by the AI cites fact ids. A fact comes from the uploaded resume, the user's context text, or a confirmed card answer. A skipped card means "do not claim".
2. **Locked identity fields.** Names, job titles, companies, dates, degrees, institutions and contact details are never edited by tailoring. The edit-op schema has no operation that can write them. The one exception is the header headline line (`rewrite_headline`, D-87; REVISED.md §1).
3. **The LLM never writes LaTeX.** LaTeX is generated only by template adapters from the content tree + style spec.
4. **Tailoring never deletes.** It can `hide` nodes, and the user can unhide them. Only the user deletes.
5. **Format belongs to the user.** Tailoring edits text and order within sections. Section-order changes are suggestions only. Style is changed only by the replica engine or the user.
6. **Fail loudly.** If a model call fails after retries, the run fails with a clear status. There are no regex "fallback" resumes. A failing edit falls back to the user's original text.
7. **Same input, same LaTeX.** Adapters and the replica engine are deterministic. The only nondeterminism is in LLM nodes, which are traced.

## Repository map

```
backend/        Python 3.12 service (FastAPI API + job worker + compile worker)
  src/shortlist/
    docmodel/   content tree, style spec, edit ops, validation
    adapters/   template adapters (jakes/, generic/): render + parse LaTeX
    replica/    PDF reading, tiering, style extraction, fonts, scoring, calibration
    compile/    Tectonic wrapper, SyncTeX layout map, page images
    tailor/     ingest + tailor graphs, claim map, cards, verifier, gap note
    llm/        ModelPort, providers, prompt loader, budgets, cost accounting
    rules/      writing-rules linter
    store/      Postgres repositories, Supabase Storage client
    api/        FastAPI app, routes, WebSocket, auth
  prompts/      versioned prompt files (see docs/LLM.md)
  fonts/        bundled OFL/Apache fonts used by the compiler
  tests/        unit/, integration/
  evals/        replica + tailoring eval runners, baselines/, reports/
web/            React + TypeScript + Vite studio
supabase/       SQL migrations
corpus/         eval data; manifests committed, real resumes are NOT (see docs/SECURITY.md)
infra/          Dockerfiles, docker-compose
```

## Commands

All commands go through the `Makefile`. If a target fails because it isn't implemented yet, that is roadmap task M0-T1. Don't work around it.

| Task | Command |
| --- | --- |
| Install everything | `make setup` |
| API (dev) | `make api` |
| Job worker | `make worker` |
| Compile worker | `make compiler` |
| Web (dev) | `make web` |
| Lint + format check | `make lint` |
| Type check | `make typecheck` |
| Unit + integration tests | `make test` |
| Replica eval | `make eval-replica` |
| Tailoring eval | `make eval-tailor` |
| Regenerate TS types from Pydantic | `make types` |
| Local Postgres / apply migrations | `make db-up` / `make db-migrate` |

Python uses `uv` (`uv run ...`, `uv add ...`). Web uses `npm`. Don't use pip, poetry, yarn or pnpm.

## Working agreement

- **Small, tested steps.** Every change ships with tests. Any change that affects output must keep `make eval-replica` / `make eval-tailor` at or above the baseline in `backend/evals/baselines/`.
- **Contract first.** API, schema or edit-op changes update the spec doc first, then the code (`/contract-change`).
- **Prompts are code.** Prompts live in `backend/prompts/`, are versioned, and change only through `/prompt-change`.
- **Keep docs true.** If you change behavior that a doc describes, update the doc in the same change.
- **Licensing:** no AGPL or GPL runtime dependencies (for example PyMuPDF and SwiftLaTeX are excluded). LGPL is allowed only when used unmodified as an installed package, e.g. psycopg 3 (D-36). Check the licence before adding any dependency.
- **Privacy:** never paste resume contents from `corpus/private/` into code, tests, logs or commit messages.
- **Reviews:** use the `truth-auditor` subagent for any change in `tailor/`, `prompts/` or edit ops. Use `fidelity-reviewer` for any change in `replica/` or `adapters/`.
