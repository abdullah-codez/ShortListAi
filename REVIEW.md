# ShortListAI — End-to-End Review

**Date:** 2026-11-11
**Scope:** Whole repository at commit `2c8a855` — backend pipeline, agents, renderer, API, frontend wizard/editor, build and deploy config.
**Method:** Read every source file, ran the existing test suite, type-checked the frontend, and ran targeted probes against the deterministic parser, linter, escaper, page-budget logic and the Tectonic renderer. No source code was changed.

Each finding notes how it was established:

- **[Verified]** — reproduced by running code during this review.
- **[Code]** — follows directly from reading the code; not executed.
- **[Plausible]** — likely, but not confirmed.

---

## Summary

| Severity | Count |
|---|---|
| Critical | 4 |
| High | 9 |
| Medium | 11 |
| Low / Notes | 8 |

**Test status:** backend `pytest` passes 7/7; frontend `tsc --noEmit` is clean. But the unit tests largely cover `agent3_strategist` / helpers, and the one true end-to-end pipeline script (`test_refactored_pipeline.py`) is a `__main__` script with no `test_` function, so pytest never collects it. A green run says little about the shipped 4-agent pipeline.

**Fix first:** C1 (nobody else can build the repo), then C2/C3 (unauthenticated compile endpoint + unescaped input to the LaTeX engine), then C4 (parser fabricates résumé content).

---

## Critical

### C1. `.gitignore` excludes the frontend API module — a fresh clone cannot build — [Verified]
`.gitignore:14` is `lib/` (a Python packaging rule). It also matches `frontend/src/lib/`. `git check-ignore -v frontend/src/lib/api.ts` → `.gitignore:14:lib/`, so the file is untracked.

`api.ts` holds every shared TypeScript type and all API calls (`createJob`, `getJob`, `updateJobAST`, `submitFeedback`, `fetchSessionStatus`), imported by `App.tsx`, `StepResult.tsx`, `FeedbackGate.tsx`, `ResumeEditor.tsx`. The project builds locally only because the file exists on disk. A clone / CI / Docker frontend build fails with `Cannot find module './lib/api'`.

**Fix:** anchor the rule (e.g. `/lib/` or a Python-scoped path) or add `!frontend/src/lib/`, then commit `api.ts`.

### C2. User-controlled fields reach the LaTeX compiler without escaping — [Verified]
Most text is escaped via `escape_latex_str`, but two paths bypass it:

1. **URLs** — `clean_url_str` (`backend/renderer/latex_escaper.py:32`) removes `\` and escapes only `#` and `%`; it leaves `{ } ^ ~ $ & _` intact. Confirmed: a URL containing braces/carets passes through unchanged into `\href{https://…}{…}` for `contact.github`, `contact.linkedin`, `contact.portfolio`, and `project.url` (`resume.tex.j2:93-95,170`).
2. **Custom-section keys** — in `resume.tex.j2:252` the raw section key is emitted as `\section{ … |upper }` and used as a loop key; the key string is never escaped.

**Confirmed impact:** a crafted `contact.github` value makes compilation abort (`TeX capacity exceeded` — an input-stack blowup), i.e. a caller can reliably break PDF generation. More generally, unescaped braces/active characters flowing into the TeX engine is the classic precondition for TeX-level control-sequence injection. The template's `titlesec` wrapper happens to neutralize some payloads on the section-key path, but the root cause (untrusted data → compiler) remains and the `.tex` is also offered for download.

**Fix:** route every field — including URLs and section keys — through `escape_latex_str`; have `clean_url_str` additionally escape `{ } ^ ~ $ & _` (or reject URLs that don't match a strict host/path allowlist); if feasible, run Tectonic with shell-escape disabled and a restricted TEXMF so file-reading primitives cannot resolve.

### C3. `POST /api/v1/jobs/{job_id}/ast` is unauthenticated, unthrottled, and not owner-bound — [Code]
`main.py:209` accepts an arbitrary `ResumeAST` for any `job_id`, recompiles LaTeX and renders PNGs, with no session/quota check. This is:
- the easiest reach for C2 (attacker fully controls the AST),
- a CPU/disk DoS (each call spawns a Tectonic subprocess + pypdfium render, unbounded),
- an **IDOR** — jobs carry no owner; anyone who knows/guesses a `job_id` can overwrite its content and read its PDF/TeX/preview via the download/preview endpoints. (`job_id` is a UUIDv4, so not trivially enumerable, but nothing binds a job to the session that created it.)

**Fix:** require the session token, bind jobs to their creating session, and rate-limit this endpoint.

### C4. The deterministic parser fabricates résumé content — [Verified]
`parse_resume_deterministic` fills missing data with invented defaults instead of leaving it empty. For an input with an experience section but no skills/education, the probe returned:
- skills: `languages="Python, SQL"`, `frameworks="FastAPI, Docker"`, `tools="Git, Linux"` (`agent1_parser.py:765-768`)
- education: `("University", "Bachelor of Science", "2024")` (`agent1_parser.py:308,364`)

Experience/project fallbacks are similar (`"Contributed to core engineering projects."`, `"Company"`, `"Engineer"`, `"2022 -- Present"`). This path runs as Agent 2's ground truth whenever the LLM is unavailable or returns invalid JSON — exactly the fallback the app advertises as "never inventing qualifications." A candidate could receive a résumé claiming a degree they don't have, which is a correctness **and** reputational/trust problem given the product's core promise.

**Fix:** emit empty sections (or omit them) rather than synthetic defaults; surface "couldn't parse X" to the UI instead of inventing it.

---

## High

### H1. Beta quota is trivially bypassable and charged incorrectly — [Code]
Quota keys on a client-held `session_token` cookie (`main.py:38-41`). Clearing cookies / incognito / any non-browser client yields unlimited generations. Worse, `increment_generation_count` runs **before** the pipeline (`main.py:86`), so a run that later fails still consumes one of the user's 2 daily generations. Nothing resets the count on a schedule, so the FeedbackGate copy "Your daily generations reset at midnight" is false (see also H2).

### H2. All state is in-memory; Supabase is never active — [Verified]
`import supabase` → `ModuleNotFoundError` (not in `requirements.txt`), so `db` always uses in-process dicts (`supabase_client.py:16-31`). Consequences:
- `local_jobs` / `local_sessions` grow unbounded (memory leak).
- A backend restart loses all jobs → `get_job` returns `None`, and `/download` + `/ast` 404 for already-finished résumés whose PDFs still sit on disk.
- Quota resets on restart; "resets at midnight" is never implemented.
- `storage/outputs/<job_id>/` dirs accumulate forever (dozens of stale dirs already present).

### H3. CORS reflects any origin **with** credentials — [Verified]
`allow_origins=["*"]` + `allow_credentials=True` (`main.py:27-33`). Starlette 1.3.1's `CORSMiddleware.send` handles this combo by reflecting the caller's `Origin` into `Access-Control-Allow-Origin` and sending `Allow-Credentials: true` (confirmed in source). So instead of failing, it turns into "allow every origin with credentials" — any website can make credentialed calls to the API as the visitor. Today the app is same-origin (frontend mounted from `dist/`), so the blast radius is limited, but the config is actively unsafe if the API is ever exposed.

**Fix:** list explicit allowed origins, or drop `allow_credentials` if cross-origin cookies aren't needed.

### H4. No server-side upload validation — [Code]
`create_resume_job` does `await resume_file.read()` with no size cap and no content-type/extension check (`main.py:89`). "Max 10MB" is frontend-only. Large uploads are read fully into memory (DoS); unknown types fall through to `decode(errors="ignore")` and parse as garbage.

### H5. Docker image is missing runtime dependencies — [Code]
`pypdfium2` is imported in `main.py`, `pipeline.py` and `agent1_parser.py` but is **not** in `requirements.txt` (only `pypdf` is). The Dockerfile installs TeX Live but not Tectonic, and `_ensure_tectonic_binary` only auto-downloads on Windows x64 — on the Linux container it falls back to `pdflatex`. The template uses `\usepackage{newtxtext}` and Tectonic-oriented font handling; whether `texlive-latex-base/-recommended/-extra` cover `newtxtext` under `pdflatex` is unverified. Net: the container likely fails at import (missing `pypdfium2`) or at preview generation. **[Plausible]** for the exact failure mode; **[Code]** for the missing dependency.

### H6. LLM provider fallback can't actually fall back for the DeepSeek models — [Code]
`llm_client.complete_json` (`agent1_parser`/all agents request `model="DeepSeek-…"`) resolves to a `/`-containing model name, which restricts `candidate_providers` to OpenRouter only (`llm_client.py:199-203`), falling back to `deepseek-direct` **only if** `DEEPSEEK_API_KEY` is set. Groq/OpenAI are never tried for these calls even when configured. If OpenRouter rate-limits or errors, the agent silently drops to its deterministic fallback — which, per C4, fabricates content. So a transient OpenRouter outage degrades output quality without any signal to the user.

### H7. Backslashes in body text render as `\{}` — [Verified]
`escape_latex_str("C:\x")` → `C:\textbackslash\{\}x`, which typesets as `C:\{}x` (stray braces) rather than `C:\x`. The escape order appends `\{` `\}` from `\textbackslash{}`'s own braces because `{`/`}` are escaped **after** `\`. The replacement should use a brace-free form (e.g. `\textbackslash ` or `{\textbackslash}` inserted last). Cosmetic but visible on any path/regex/Windows content in a bullet.

### H8. `fix_broken_ligatures` corrupts legitimate text — [Verified]
The regex `\b([B-HJ-Z])\s+([a-zA-Z]{2,})\b` (`agent1_parser.py:132`) joins a single capital letter to the next word to repair PDF kerning splits. Probes:
- `"Languages: C Python Java"` → `"Languages: CPython Java"`
- `"John F Kennedy"` → `"John FKennedy"`
- `"Plan B for growth"` → `"Plan Bfor growth"`

Any real middle initial, standalone-letter skill (C, R), or "Plan B"-style phrase gets mangled. Runs unconditionally on all extracted text.

### H9. `calculate_yoe` over-counts and drives page budget — [Verified]
A 3-month internship (`"Jun 2023 -- Aug 2023"`) yields **1 year** (`max(12, …)` per job, months ignored; `agent1_parser.py:216-233`). Several short roles each floor to 12 months, inflating YoE, which feeds `page_budget` and seniority. Combined with the page-budget estimator (M9) this pushes résumés to 2 pages unexpectedly.

---

## Medium

### M1. `conservative` stretch level is dead and would misbehave — [Verified]
Backend `StretchLevel` has `conservative` (`schemas/resume.py:6`) but the UI only offers `moderate`/`aggressive` (`StepStretch.tsx`; `api.ts` types it as `'moderate' | 'aggressive'`). Agent 3 only special-cases `moderate` (empties adjacent skills) and `aggressive` (`grep` confirms no `conservative` reference). If `conservative` were ever sent, the LLM's adjacent-skill injections would **not** be stripped — the opposite of "facts only."

### M2. `page_budget` is computed but never used by the template — [Verified]
`enforce_page_budget` sets `ast.page_budget` (probe: a 6-job résumé → `2`), but `resume.tex.j2` never references `page_budget` (confirmed absent). LaTeX simply flows onto however many pages the content needs, so the whole budget computation (and the "zero deletions" promise around it) has no effect on output. `lint_report.estimated_line_count` is then overwritten with `len(ast.experience) * 4` (`pipeline.py:456`), discarding the real estimate.

### M3. Linter mangles non-skill tokens via over-broad canonical rules — [Verified]
`CANONICAL_SPELLINGS` includes `(\bGit[Hh]ub\b, 'Git')` applied to **bullet text**, not just skills (`agent5_linter.py:167-170`). Probe: `"Built CI with GitHub Actions and published to github.com/foo"` → `"Built CI with Git Actions and published to Git.com/foo"`. "GitHub Actions" (a real product) and the URL both get corrupted.

### M4. Pronoun stripper misfires on "I/O" — [Verified]
`^(I|We|Our|My)\b` with `re.IGNORECASE` (`agent5_linter.py:154`). A bullet starting `"I/O throughput improved 2x"` matches `I\b` and is reported as a pronoun fix (probe: `pronoun_violations_fixed=1`). Here the regex didn't rewrite the text because of the `\s+` in the replacement pattern, but it still deducts score and logs a false fix; a bullet like `"I handled X"` is correctly stripped while `"I/O"` is a false positive in the report.

### M5. Unknown sections are dropped or merged into the previous section — [Verified]
A résumé with a `VOLUNTEER WORK` heading not in `KNOWN_SECTIONS` isn't captured as a custom section; probe shows `custom_sections={}` and the heading text merged into the prior experience bullet (`"did x VOLUNTEER WORK"`). `split_sections` only recognizes headings in the fixed synonym list, so genuinely custom résumé sections are lost or corrupt the neighboring section — contradicting the "zero deletions / preserve any candidate-specific section" claim.

### M6. Deterministic AST drops `libraries`, `platforms`, `technologies` in some paths — [Verified]
`_build_deterministic_ast_from_profile` maps only `languages`, `frameworks`, and `tools + technologies` into categories (`agent4_resume_writer.py:143-169`). Probe with a profile having `libraries=["LangChain"]`, `platforms=["AWS"]` produced only `[('Languages','Python')]` — LangChain and AWS silently vanished. (The richer Agent-2 profile keeps them, but the fallback assembler loses them.)

### M7. `increment` + fire-and-forget WebSocket sends — [Code]
`on_progress` calls `asyncio.create_task(ws.send_json(payload))` (`main.py:97`) without retaining the task or pruning dead sockets. Exceptions are swallowed ("Task was destroyed but it is pending"), and closed clients are only removed on explicit disconnect; `active_websockets` can accumulate stale entries.

### M8. Frontend progress bar is pure theater, decoupled from real progress — [Code]
`App.tsx:57-90` animates 8→75% on a 5.5s ease curve then crawls, capping at 95% until a terminal event. Backend `pct` only nudges it if ahead. A fast pipeline still shows a staged fake crawl; a slow/stuck one sits at 95%. Minor UX honesty issue but can mask real latency.

### M9. Page-line estimator uses a flat 95-char heuristic — [Code]
`page_budget.py` estimates wrap with `CHARS_PER_LINE = 95` regardless of the actual 10pt Times metrics, bold/section weights, or the compact margins the template sets. The 56/115-line thresholds are therefore guesses; combined with M2 they don't affect output anyway.

### M10. Date normalization is inconsistent — [Verified]
`clean_dates` (`agent5_linter.py:71-77`) turns `"06-2022 – Present"` into `"06 -- 2022 -- Present"` — the `MM-YYYY` hyphen is treated as a range separator, producing a nonsense triple range. Also the abbreviation-period regex lists `Jan|Feb|Mar|Apr|Aug|Sept?|Oct|Nov|Dec` but omits `May|Jun|Jul`.

### M11. `_extract_json` strips `//` and trailing commas heuristically — [Code]
`llm_client.py:48-58` deletes `//` to end-of-line when quote-count is even. URLs are guarded, but any JSON string value legitimately containing `//` mid-string after an even number of quotes on that line can be truncated. Narrow, but it's silent data loss in model output.

---

## Low / Notes

- **L1.** `test_refactored_pipeline.py` defines `async def main()` + `asyncio.run(main())` under `__main__`, no `test_` function — pytest never runs it. The suite that passes is `test_components.py`, which exercises `agent3_strategist` and helpers, not the live 4-agent pipeline. — [Verified]
- **L2.** Dead code: `agent1_parser.parse_resume` + its `SYSTEM_PROMPT` (the LLM parse path, ~959-1009) are unused by the current pipeline (Agent 2 uses `parse_resume_deterministic` + its own prompt). Also `agent2_jd_analyzer.py`, `agent3_strategist.py`, `agent4_rewriter.py` appear to be prior-architecture leftovers. Confusing next to the "exactly 4 LLM calls" docs. — [Code]
- **L3.** Default ATS score differs: `StepResult.tsx:130` uses `98` when `lint_report` is missing; backend `LintReport.overall_score` defaults to `100`. Cosmetic. — [Code]
- **L4.** `download_resume` serves whatever is on disk by stored absolute path; with H2 this is why restarts 404. Absolute paths also won't survive moving the storage dir between machines. — [Code]
- **L5.** `get_preview_page` builds `OUTPUT_DIR / job_id / page_{idx}.png` from the path param. `{job_id}` won't match slashes in FastAPI routing, so classic traversal is blocked, but there's no validation that `job_id` is a UUID — worth asserting. — [Code]
- **L6.** Secrets hygiene is good: `.env` is git-ignored and untracked; `.env.example` is clean. — [Verified]
- **L7.** `requirements.txt` pins only lower bounds (`>=`), so builds aren't reproducible; a future breaking release of FastAPI/pydantic/openai can silently break the image. — [Code]
- **L8.** `on_progress` uses `asyncio.create_task` from within a callback invoked on the event-loop thread — OK today, but if `notify` is ever called from an executor thread (the agents run in `run_in_executor`), `create_task` would raise "no running event loop". Currently stage notifications are emitted from the coroutine, so it holds, but it's fragile. — [Code]

---

## What works well

- Backend unit tests pass 7/7; frontend `tsc --noEmit` is clean.
- Tectonic compiles a valid multi-section résumé locally, and `escape_latex_str` correctly handles ordinary body text for `& % $ # _ { } ~ ^` (verified: `50% & #1 a_b` renders literally) — the gaps are specifically URLs, section keys, and the backslash case (C2, H7).
- Deterministic fallbacks exist at every agent and the `_extract_json` recovery is robust, so the pipeline degrades to *some* output when the LLM misbehaves — the problem is that the fallback invents content (C4) rather than that it crashes.
- Zero-deletion guards (preserving jobs/projects/sections when the LLM drops them) are a thoughtful correctness safeguard in Agents 2 and 4.
- The live editor's AST round-trip (`updateJobAST` → recompile → preview) is coherent and the section reorder/add/remove logic is consistent with the renderer's `section_order` contract.
