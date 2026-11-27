# Implementation Log — Critical Fixes

**Date:** 2026-11-11
**Author:** Review remediation pass (see `REVIEW.md` for the full audit).
**Scope:** The 4 Critical findings (C1–C4) from `REVIEW.md`. Nothing else was changed.

All changes were verified by running the backend test suite (7/7 pass) plus targeted probes and a FastAPI `TestClient`. No LaTeX exploit payloads are reproduced here; the security items are described at the remediation level.

---

## C1 — `.gitignore` excluded the frontend API module

**Problem:** The Python packaging rule `lib/` (unanchored) also matched `frontend/src/lib/`, so `frontend/src/lib/api.ts` — which holds every shared type and all API calls — was untracked. A fresh clone / CI / Docker frontend build failed with `Cannot find module './lib/api'`.

**Fix (`.gitignore`):**
- Anchored the Python packaging rules to the repo root so they no longer match application source paths:
  - `lib/` → `/lib/`
  - `lib64/` → `/lib64/`
  - `dist/` → `/dist/`
- `frontend/dist/` is still ignored via its own explicit later rule.

**Verification:**
- `git check-ignore -v frontend/src/lib/api.ts` → no match (exit 1); the file is now trackable (`git status` shows `frontend/src/lib/` as untracked).
- `git check-ignore -v frontend/dist/index.html` → still ignored via `.gitignore:frontend/dist/`.

**Follow-up required (not code):** run `git add frontend/src/lib/api.ts` and commit it so the frontend builds elsewhere.

---

## C2 — User-controlled fields reached the LaTeX compiler unescaped

**Problem:** Two inputs bypassed `escape_latex_str` and flowed into the LaTeX engine:
1. **URLs** (`contact.github/linkedin/portfolio`, `project.url`) via `clean_url_str`, which left `{ } ^ ~ $ & _` unescaped. A crafted URL could abort compilation (compile DoS) and is the classic precondition for TeX-level injection.
2. **Custom-section keys** emitted into `\section{ … |upper }` in the template — the raw key was never escaped.

**Fix (`backend/renderer/latex_escaper.py`):**
- Hardened `clean_url_str` to drop backslashes and escape **all** remaining LaTeX-active characters (`& % # _ { } $ ~ ^`), so a URL cannot break out of `\href{...}`.
- Added `sanitize_section_token()` for section identifiers/titles that pass through Jinja's `|upper`. It **drops** structural TeX characters (`\ { } $ ^ ~`) rather than escaping them, because their escaped forms (e.g. `\textbackslash`) expand to letter-commands that `|upper` would corrupt into a broken control sequence; it escapes the remaining name-plausible specials (`& % # _`), which survive `|upper` intact.
- Applied `sanitize_section_token()` **consistently** to `custom_sections` keys, the `section_order` list, and `section_titles` keys *and* values, so cross-lookups (`section_name in custom_sections`, `section_titles.get(...)`) still line up. Plain ASCII keys such as `education`/`experience` are unchanged, so the template's `section_name == "education"` branches still work.

**Verification (probes):**
- `clean_url_str("github.com/x}{^ab~c")` now returns a fully escaped string (`\}`, `\{`, `\textasciicircum{}`, `\textasciitilde{}`).
- A previously compile-breaking `contact.github` value now **compiles cleanly**.
- A hostile custom-section key containing TeX control sequences is reduced to inert text and **compiles cleanly**.
- `sanitize_section_token("education")` → `"education"` (unchanged), confirming known sections are unaffected.

---

## C3 — `/api/v1/jobs/{job_id}/ast` was unauthenticated, unthrottled, and not owner-bound

**Problem:** Anyone could POST an arbitrary `ResumeAST` for any `job_id`, triggering a LaTeX compile + PNG render with no session check and no quota — the easiest reach for C2, a CPU/disk DoS vector, and an IDOR (jobs had no owner).

**Fix:**
- **`backend/schemas/job.py`:** added `session_token: Optional[str]` to `ResumeJob`.
- **`backend/main.py`:**
  - `create_resume_job` now records the creating `session_token` on the job.
  - `update_resume_ast` now takes `session_token = Depends(get_or_set_session_token)` and returns **403** when a job is owned by a different session. (Legacy jobs with no recorded owner remain accessible for backward compatibility; any owned job is strictly enforced.)
  - Added an in-memory rolling-window rate limiter (`_check_recompile_rate_limit`): max **60 recompiles / 60s per session**, returning **429** when exceeded. A legitimate editor debounces at ~1 req/sec, so real usage is never affected.

**Verification (FastAPI `TestClient`):**
- Wrong session → **403**; unknown job → **404**; owning session → **200** (one real compile succeeds).
- Rate limiter raises **429** on call #61 within the window.

**Known limitation:** the Supabase persistence dict in `supabase_client.save_job` does not yet write `session_token` (to avoid assuming a column exists in an inactive/optional backend). In the active in-memory store the owner is enforced; if Supabase is ever enabled, jobs round-tripped through it would be treated as legacy/unowned until that column + mapping is added. Noted for a follow-up.

---

## C4 — The deterministic parser fabricated résumé content

**Problem:** `parse_resume_deterministic` filled missing data with invented, plausible-looking defaults — a fake degree (`University` / `Bachelor of Science` / `2024`), fake skills (`Python, SQL` / `FastAPI, Docker` / `Git, Linux`), and placeholder bullets. This path is Agent 2's ground truth whenever the LLM is unavailable or returns invalid JSON, directly contradicting the product's "never invent qualifications" promise.

**Fix (`backend/agents/agent1_parser.py`):**
- `_extract_education_deterministic`: returns `[]` instead of a fabricated degree (both the empty-input guard and the final return).
- `_extract_skills_deterministic`: leaves `languages`/`frameworks`/`tools` **blank** when absent instead of injecting `"Python, SQL"` etc.
- `_build_experience_entry`: keeps only the bullets actually parsed; no `"Contributed to core engineering projects."` filler.
- `_build_project_entry`: keeps only parsed bullets; no `"Designed and implemented application features."` filler.

Downstream is unaffected: the LaTeX template already guards every section (`{% if section_name == "education" and education %}`, the skills `if` guard, etc.), and `parse_resume_deterministic` only adds a section to `section_order` when it has real content, so empty sections simply don't render.

**Verification (probe):** parsing a résumé with an experience section but no education/skills now yields `education=[]`, empty skill strings, and `section_order=['experience']` only — nothing invented.

**Note:** generic parse-failure *labels* (`company="Company"`, `title="Engineer"` when a header can't be classified) were intentionally left as-is. They are structural placeholders, not plausible false credentials, and changing them risks destabilizing the parser's header/bullet detection. Flagged as a possible lower-priority follow-up.

---

## Test & build status after changes

- Backend: `pytest backend/tests` → **7 passed**.
- Python syntax check of all edited modules → OK.
- Frontend: unchanged (`api.ts` was only untracked, not modified); previously `tsc --noEmit` was clean.

## Files changed

| File | Finding | Change |
|---|---|---|
| `.gitignore` | C1 | Anchored `lib/`, `lib64/`, `dist/` to repo root |
| `backend/renderer/latex_escaper.py` | C2 | Hardened `clean_url_str`; added + applied `sanitize_section_token` |
| `backend/schemas/job.py` | C3 | Added `session_token` to `ResumeJob` |
| `backend/main.py` | C3 | Owner check + rate limit on `/ast`; record owner on create |
| `backend/agents/agent1_parser.py` | C4 | Removed fabricated education/skills/bullet defaults |

## Not addressed (still open in `REVIEW.md`)

All **High / Medium / Low** findings remain open, including: the beta-quota bypass and pre-charge (H1), in-memory-only state / missing Supabase dependency (H2), CORS origin reflection with credentials (H3), server-side upload limits (H4), the Docker image missing `pypdfium2`/Tectonic (H5), the LLM provider-fallback gap (H6), backslash body-text rendering (H7), `fix_broken_ligatures` corruption (H8), and YoE over-counting (H9).
