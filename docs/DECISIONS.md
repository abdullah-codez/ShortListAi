# Decisions

This is the record of choices that code may rely on. **If something isn't here or in a spec, ask the user before implementing it**, then add it here.

Format: `ID · date · decision · why`. To change a decision, add a new entry that supersedes it. Never edit history.

## Decided

| ID | Date | Decision | Why |
| --- | --- | --- | --- |
| D-01 | 2026-11-27 | Start a fresh repo. v1 is frozen at tag `v1-final`, and only the pieces listed in `MIGRATION_FROM_V1.md` are ported | The architecture changed fundamentally; carrying the v1 pipeline would add clutter and hidden fabrication paths |
| D-02 | 2026-11-27 | v1 accepts PDF uploads only | Most target users upload PDFs; this keeps one ingest path |
| D-03 | 2026-11-27 | The LLM never writes LaTeX; adapters generate it from content tree + style spec | Editable, safe, deterministic output; this is what makes the studio possible |
| D-04 | 2026-11-27 | Document = content tree + style spec + adapter; versions are immutable; base vs tailored documents | Undo/redo, per-change review, reuse of the replica across JDs |
| D-05 | 2026-11-27 | Replica tiers: A (known template families, Jake's first), B (generic single-column), C (unsupported → template picker) | Honest fidelity promise; exact where it's possible |
| D-06 | 2026-11-27 | Identity fields are locked for tailoring; tailoring hides, never deletes | Trust; the format belongs to the user |
| D-07 | 2026-11-27 | The tailoring writer returns edit operations, not documents | Untouched text stays byte-identical; changes are reviewable one by one; fewer output tokens |
| D-08 | 2026-11-27 | Section-order changes from AI are suggestions, never applied | The user's structure is part of their format |
| D-09 | 2026-11-27 | Claim map states met / confirm / gap; at most 5 cards; skip = no claim; answers saved per user and reused | Removes guesswork without nagging; later runs ask less |
| D-10 | 2026-11-27 | Skill equivalence only through the `canon.py` table, specific → general | Blocks "vector database → Pinecone"-style inflation |
| D-11 | 2026-11-27 | One JD per run in v1 | Simplicity; batch mode later, built on saved answers |
| D-12 | 2026-11-27 | DeepSeek `deepseek-flash` (extract, verify) and `deepseek-v4-pro` (plan, write) behind `ModelPort`; thinking off by default | Cost (about $0.057 per run at peak) with one strong step |
| D-13 | 2026-11-27 | The per-run support check uses the same model family; a cross-family audit runs in CI and on 10% of runs | The per-run check is narrow and mostly deterministic; the audit catches family blind spots |
| D-14 | 2026-11-27 | Compile on the server with Tectonic `--untrusted --synctex`; browser compile deferred | Reliability now; BusyTeX is alpha |
| D-15 | 2026-11-27 | The job queue is a Postgres table (`SKIP LOCKED` + `LISTEN/NOTIFY`); no Redis | One less service at beta scale |
| D-16 | 2026-11-27 | LangGraph with the Postgres checkpointer for the ingest and tailor graphs | Durable interrupt for cards; the developer already knows LangGraph |
| D-17 | 2026-11-27 | No AGPL/GPL runtime dependencies (excludes PyMuPDF, SwiftLaTeX) | Hosted product licensing |
| D-18 | 2026-11-27 | Writing rules are errors on AI text and suggestions on user text; document conventions win | Quality without overwriting the user's style |
| D-19 | 2026-11-27 | Fit keeps the base page count: tighten once, then hide up to 6; never auto-shrink fonts or margins | The format promise |
| D-20 | 2026-11-27 | Studio = drag to reorder + click to edit + code pane + style panel; no free positioning | Works with LaTeX flow and ATS parsing |
| D-21 | 2026-11-27 | Python with `uv`, web with `npm` | One tool each |
| D-22 | 2026-11-27 | Real resumes never enter git; consented corpus lives in `corpus/private/` and a private bucket | Privacy |
| D-23 | 2026-11-27 | No `[X%]` placeholders in output; missing metrics become cards or are left out | A placeholder shipped by mistake is a false claim |
| D-24 | 2026-11-27 | Each resume has a base document; tailor runs fork from its current version; any version can be promoted to base | Users improve their master copy over time |
| D-25 | 2026-11-27 | Jinja2 templates use custom delimiters `<< >>` (expressions) and `<% %>` (statements) | Avoids clashes with LaTeX braces; templates stay readable |
| D-26 | 2026-11-27 | **Supersedes the "fresh repo" part of D-01.** v2 lives in the same GitHub repo as v1 (`abdullah-codez/ShortListAi`). `main` is v2. v2's first commit sits on top of `v1-final` and removes every v1 file, so `main` moves forward without a force-push. v1 is archived at tag `v1-final` and branch `v1`, and gets no new commits. The local v1 clone (`D:\Github Projects\ATS_Resume`) is read-only reference material | One repo for the product; v1 history kept, with no rewritten refs; the boundary commit makes the split obvious |
| D-27 | 2026-11-27 | M0-T3 ports only the standalone v1 pieces. The Jake's template rewrite moves to M1-T3, the `main.py` API patterns to M1-T10, the `StepResult` compile-sequence pattern to M4-T2, and the Tailwind tokens to M4-T1 (if O-09 confirms). The "When" column in `MIGRATION_FROM_V1.md` → "Port" is authoritative | Those pieces depend on code (StyleSpec, API, studio) that doesn't exist in M0 |
| D-28 | 2026-11-27 | Until M1-T1, tailoring-case resumes are plain text (`corpus/tailoring/resumes/<id>.txt`). M1-T1 converts them to `<id>.tree.json` and repoints the cases | The content-tree schema doesn't exist before M1-T1; hand-written unvalidated trees would drift from it |
| D-29 | 2026-11-27 | The 3 seed cases are `split: dev`. Held-out cases (≥ 10, synthetic: student, career-changer and senior profiles) are written in M3-T6b, committed frozen, and never used while iterating on prompts. Gate M3 runs on them | A gate measured on cases used for tuning isn't a gate |
| D-30 | 2026-11-27 | Per-case `expect` keys are exactly `must_met_min` (int, required), `must_contain_terms` (list, optional), `forbidden_terms` (list, optional) and `max_cards` (int, optional, default 5). `fabrications`, `locked_drift`, `rule_errors` and `fits` are checked globally on every case | Keeps the case schema small; the invariants apply everywhere, not per case |
| D-31 | 2026-11-27 | The v1 `MANUAL_TEST.md` verification checklists are dropped, not translated. Each seed case's trap requirement is drafted from the JD and reviewed by the user before it's committed. Candidate 3's absent list includes Kubernetes and vector-database partitioning, and its scripted answers skip both | v1 checklists reward stretch modes and placeholders that v2 forbids (D-09, D-23); the C3 case proves that skipped cards never reach the page |
| D-32 | 2026-11-27 | **Resolves O-04.** Beta daily quota is 10 tailor runs per user (`DAILY_TAILOR_RUNS_PER_USER=10`) | User decision |
| D-33 | 2026-11-27 | The GitHub repo stays **public**. The licence (O-08) is still open; until it's decided there is no LICENSE file, which means all rights reserved | User decision |
| D-34 | 2026-11-27 | **Amends the dependency direction in `ARCHITECTURE.md`:** `api` may import `adapters` | `GET/PUT /documents/{id}/latex` (`API.md`) render and parse synchronously; both are deterministic and make no LLM calls |
| D-35 | 2026-11-27 | Local and CI Postgres is plain Postgres 16 plus a **dev-only Supabase Auth shim** (`infra/postgres/init/00_supabase_auth_shim.sql`: `auth` schema, `auth.users`, `auth.uid()`, `anon`/`authenticated`/`service_role` roles). The shim is never placed in `supabase/migrations/`. Tests mint their own JWTs | Migrations reference `auth.users` and RLS needs `auth.uid()`; this keeps the dev stack small |
| D-36 | 2026-11-27 | **Clarifies D-17:** LGPL libraries are allowed when used unmodified as installed packages (e.g. psycopg 3). AGPL and GPL remain banned | psycopg 3 is the specified driver and is LGPL-3.0 |
| D-37 | 2026-11-27 | `make types` uses `json-schema-to-typescript` (MIT) to turn `web/src/api/schema.json` into `types.gen.ts` | Reads the schema `export_schema` already writes |
| D-38 | 2026-11-27 | Tailwind CSS v4 (via `@tailwindcss/vite`), React 18 (per `ARCHITECTURE.md`) | Same Tailwind major as v1 (`^4.3.5`), so O-09's token port stays simple |

## Open (proposed default in **bold**; confirm with the user before relying on it)

| ID | Question | Proposed default | Blocks |
| --- | --- | --- | --- |
| O-01 | Auth method | **Supabase Auth: email one-time code + Google OAuth** | M1-T10 |
| O-02 | Hosting | **One small VPS running docker compose (api, worker, compiler) + Supabase cloud**; alternatives: Fly.io, Render | M5-T3 |
| O-03 | Cross-family audit provider | **Whichever cheap non-DeepSeek model passes judge validation** (candidates: a Gemini Flash tier, an OpenAI mini tier, Claude Haiku) | M3-T11 |
| O-04 | ~~Daily quota per user in beta~~ Resolved by D-32 | — | — |
| O-05 | Product analytics for beta metrics | **None; compute from Postgres** | M5-T4 |
| O-06 | Final bundled font list | **List in ROADMAP M1-T2, extended by corpus frequency** | M1-T2, M2-T5 |
| O-07 | Send prompt/response bodies to tracing? | **No; metadata only** until a self-hosted Langfuse exists and the privacy notice covers it | M3-T1 |
| O-08 | Repository licence | **No LICENSE file (all rights reserved)**; the repo itself is public per D-33 | open-source or commercial release |
| O-09 | Web visual design | **Reuse v1's dark theme tokens** from its Tailwind config | M4-T1 |
| O-10 | Card wait before auto-skip | **10 minutes** (`CARD_TIMEOUT_S=600`) | M3-T6 |
| O-11 | What may `store`, `llm` and `rules` import? (Unconstrained by import-linter until decided; the user chose to revisit later.) | **store → docmodel; llm → store (for `llm_calls` rows); rules → docmodel; plus config/logs** | M2-T4, M3-T1 (decide before the first `llm` or `rules` code lands) |
