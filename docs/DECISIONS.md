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
| D-39 | 2026-11-27 | `href_target()` keeps `http`, `https` and `mailto` URLs as written, adds `https://` when there is no scheme, and returns no target for any other scheme (`javascript:`, `file:`, …). The adapter then renders that text unlinked | The tree stores URLs as the PDF had them; an allow-list keeps unsafe link types out of generated PDFs |
| D-40 | 2026-11-27 | Coursework headings ("Relevant Coursework", "Courses", …) map to section type `custom`, keeping the heading as written | v2 has no coursework section type; `custom` changes nothing about the user's format |
| D-41 | 2026-11-27 | Each compile runs in a fresh, empty temporary directory that is removed afterwards. This replaces v1's per-job folder and in-process lock (R6, R7) | Nothing is shared, so there is nothing to race on and nothing stale to serve, and it works across processes |
| D-42 | 2026-11-27 | The S10 test (close pypdfium2 documents) moves to M1-T4, where page rendering arrives. The F9 test (short items like "Chess" survive) moves to M1-T6, where line extraction arrives | Neither has code to test in M0 |
| D-43 | 2026-11-27 | **Resolves O-11 for `rules`.** `rules` may import `docmodel`, plus `config`/`logs`, and nothing else. import-linter enforces this. `store` and `llm` stay open under O-11 | The first `rules` code landed in M0-T3; this is O-11's proposed default (the user asked for recommended defaults to be taken) |
| D-44 | 2026-11-27 | `rules/canon.py` matches in two directions. `supports()` (fact support) is strict. In prose, single letters and ordinary-word skills (Go, Rust, Flask, Spring, Julia, …) never count, and other ≤ 2-character terms need exact case (IT, ML) with no neighbouring hyphen, `&` or `.`. In skills rows, ≤ 2-character terms count only as whole row tokens. `mentions()` (what new text claims) is loose: case-insensitive, any term length, hyphens don't block ("C-based" mentions C). An empty term raises. GitHub → Git (S4) is display-only; skill ids keep GitHub, GitLab and Git distinct. The cost: "Built UIs in React" alone doesn't support React, so such skills need a skills row, tech list or card. M3-T4 may relax this only with context cues reviewed by `truth-auditor` | A false "supports" is a false claim, and a false "mentions" only fails an op safely. Found by the `truth-auditor` review of the v1 port, which inherited these false matches |
| D-45 | 2026-11-27 | **Extends D-39.** `tel:` links are also kept, with RFC 3966 parameters (`;ext=22`), and a bare email address (`jane@x.com`) becomes a `mailto:` link. A `mailto:` query (`?subject=…&cc=…`) keeps its structure. `escape_latex` turns line and paragraph breaks into one space and raises `UnrenderableText` for any other control character or lone surrogate | Phone links are common in resumes, so dropping them loses format. Control characters either break one-line-per-node or stop the compile, so they fail loudly at ingest instead. Found by the `fidelity-reviewer` |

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
| O-11 | What may `store` and `llm` import? (`rules` was resolved by D-43. These two are unconstrained by import-linter until decided.) | **store → docmodel; llm → store (for `llm_calls` rows); plus config/logs** | M2-T4, M3-T1 (decide before the first `store` or `llm` code lands) |
| O-12 | Strict prose support for skills outside a reviewed vocabulary. Today `canon.supports` in prose still matches any term longer than 2 characters that isn't in `ORDINARY_WORD_SKILLS`, whatever its case ("Fluent in Spanish" → Fluent, "assembly line" → Assembly) | **In prose, only terms in a reviewed vocabulary count (`CANONICAL_TERMS` minus ordinary words, plus additions reviewed by `truth-auditor`). Other terms count only from skills rows, tech lists or cards.** Measure the extra cards in the M3-T4 eval | M3-T4 (before `supports` feeds `guard_claims`) |
