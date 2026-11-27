# REPORTFIX — Bug Hunt & Fixes

**Date:** 2026-11-17
**Scope:** Whole application: backend API, 4-agent pipeline, parser, linter, LaTeX renderer, persistence, Docker setup, React frontend.
**Starting point:** Working tree on top of `2c8a855`, which already held the fixes for the four Critical findings in `REVIEW.md` (C1–C4, documented in `IMPLEMENTATION.md`). This pass re-checked those fixes, worked through the open High/Medium/Low findings from `REVIEW.md`, and found a number of new bugs.

## How the fixes were verified

- **Backend tests:** `pytest backend/tests` gives **24 passed**: the 7 original tests plus 17 new regression tests in `backend/tests/test_bugfixes.py`.
- **Frontend:** `tsc --noEmit` is clean and `vite build` succeeds. The build was written to a scratch directory, so the existing `frontend/dist` was not touched.
- **End-to-end:** I ran a full API run through FastAPI's `TestClient` with every LLM key forced empty, so it used the deterministic path and nothing was sent to an external provider. The run covered:
  - upload → pipeline → PDF → recompile
  - authorization (403s)
  - upload validation
  - quota refund after a failed run, and the daily reset
  - a check that the session token does not leak
- **Real LaTeX probes:** I compiled resumes with Tectonic and read the PDF text layer and link annotations back with pypdf/pypdfium2. This confirmed the URL and backslash bugs and then confirmed the fixes.

Tags below: **[Verified]** means I reproduced it before the fix and/or confirmed the fix by running code. **[Code]** means the problem follows directly from reading the code.

---

## 1. Bugs fixed

### 1.1 Correctness of the generated resume (the product's core promise)

| # | Bug | Fix | Files |
|---|---|---|---|
| F1 | **The parser still invented content after the C4 fix.** A detected education line with no degree became "Bachelor of Science". A missing graduation date became "2024". A job with no dates became "2022 -- Present", a job with no title became "Engineer", projects got the tech stack "Python, Git", and a missing email became `candidate@example.com`. All of these end up on the PDF as if they were facts. [Verified] | Missing values are now left blank. `EducationEntry.grad_date` now defaults to `None` (it was `"2024"`). The template skips an empty email. | `agents/agent1_parser.py`, `schemas/resume.py`, `templates/resume.tex.j2` |
| F2 | **Populated sections were dropped from the PDF.** The template only renders sections listed in `section_order`. `pipeline.py` built `original_resume_ast` with `GapAnalysisStrategy()`, whose default order always replaced the candidate's own order. That lost publications, awards, leadership and custom sections. An LLM order that left out a section, or a section restored by the zero-deletion guards, was also never printed. [Verified] | New `reconcile_section_order()` adds every populated section (summary first). It runs before linting and on the original AST. The deterministic assembler now prefers the profile's order over the generic default. | `pipeline.py`, `agents/agent4_resume_writer.py` |
| F3 | **`conservative` mode could inject skills.** Agent 3 only stripped adjacent skills in `moderate` mode, so the strictest "facts only" mode kept them (REVIEW M1). [Code] | Adjacent skills are stripped for every mode except `aggressive`. In aggressive mode they are capped at the 2 the prompt allows. | `agents/agent3_gap_analysis.py` |
| F4 | **Agent 4 could add skills on its own.** The writer LLM could add skills and interview warnings that the strategy never approved, even in moderate mode. [Code] | Any `injected_skills` entry the strategy did not approve is removed from every skills field, and warnings are cleared when nothing was approved. | `agents/agent4_resume_writer.py` |
| F5 | **Aggressive-mode skills were invisible.** They were appended to `skills.tools`, but the template renders `skills.categories` whenever categories exist. [Code] | New `_inject_skill()` adds the skill to the category the template actually renders. It also uses whole-token matching, so "Go" no longer counts as present in "Google". | `agents/agent4_resume_writer.py` |
| F6 | **The dropped-job guard restored the wrong entries.** It appended `det_fallback.experience[i]` for indices past the LLM's count. The writer is told to reorder jobs, so this produced duplicates and still lost a job dropped from the middle. [Verified by test] | Missing entries are found by company or project name. Education and certifications are guarded the same way. | `agents/agent4_resume_writer.py` |
| F7 | **The fallback assembler lost skills** (REVIEW M6). Only `languages`, `frameworks` and `tools`+`technologies` were mapped, so `libraries`, `platforms` and any candidate-specific category ("Generative AI / Agents") disappeared. Agent 2's deterministic profile also threw away the parser's categories and the coursework line. [Verified] | Every `technical_skills` bucket is mapped, and parser categories are kept verbatim. Added `Candidate360Profile.coursework` and carried it through. Agent 2 now also protects education, certifications, summary and skills from being dropped by the LLM. | `agents/agent2_candidate_profile.py`, `agents/agent4_resume_writer.py`, `schemas/candidate_360.py` |
| F8 | **Custom sections were lost or corrupted** (REVIEW M5). Headings outside the fixed list (VOLUNTEER WORK, INTERESTS, …) were merged into the previous section's last bullet. [Verified] | Added a set of common extra headings, kept as custom sections. "Volunteer work" now maps to leadership, and "research experience" / "internships" map to experience. | `agents/agent1_parser.py` |
| F9 | **Short list items were deleted.** `_extract_list_section` dropped any item of 5 characters or fewer ("Chess", "Dutch", "IEEE"). Found by the new regression test. [Verified] | The cutoff is now ≥2 characters. | `agents/agent1_parser.py` |
| F10 | **`fix_broken_ligatures` corrupted real text** (REVIEW H8). "C Python" became "CPython", "John F Kennedy" became "John FKennedy", and "Plan B for" became "Plan Bfor". [Verified] | The repair now only applies to capitals that commonly get split by kerning (F L P T V W Y), followed by a lowercase continuation that is not a stop-word. | `agents/agent1_parser.py` |
| F11 | **`calculate_yoe` over-counted** (REVIEW H9). Every job counted as at least 12 months, months were ignored, overlapping jobs were counted twice, and unparseable dates counted as a year. [Verified] | Dates are now parsed to month precision and overlapping intervals are merged. Unparseable ranges count as 0. | `agents/agent1_parser.py` |
| F12 | **The portfolio link came from the email domain.** `jane@hotmail.com` produced the portfolio "hotmail.com", and the search ran over the whole document. [Verified] | The search is now limited to the header block. It skips anything after `@` and common mail hosts. | `agents/agent1_parser.py` |
| F13 | **Possible linter crash on `grad_date=None`.** `clean_dates(None)` raises `TypeError`, which fails the whole pipeline. An LLM returning `"grad_date": null` (a valid schema value) would trigger it. [Code] | `clean_dates` is now None-safe. | `agents/agent5_linter.py` |
| F14 | **The linter rewrote "GitHub" to "Git" in bullet text** (REVIEW M3). "GitHub Actions" became "Git Actions" and "github.com/foo" became "Git.com/foo". [Verified] | The rule only applies to a standalone `GitHub` skill token, and duplicates are removed. | `agents/agent5_linter.py` |
| F15 | **Pronoun false positive on "I/O"** (REVIEW M4). This cost score and logged a fix that never happened. [Verified] | The pattern now requires whitespace after the pronoun. Bullets are re-capitalized after a pronoun or adverb is stripped. | `agents/agent5_linter.py` |
| F16 | **Date normalization bugs** (REVIEW M10). `"06-2022"` became `"06 -- 2022"`, and the regex that removes abbreviation periods left out May, Jun and Jul. [Verified] | `MM-YYYY` and `YYYY-MM` are protected from the range rewrite, and the month list is complete. | `agents/agent5_linter.py` |
| F17 | **The JD fallback parser mis-detected terms.** `\bc\+\+\b` can never match, so C++ was never detected. "intern" matched "internal" (rated the role junior), "lead" matched "leadership" (rated it senior), and when no tech was found it made up the keywords "Python, Docker, Git". [Verified] | Matching now uses symbol-aware word boundaries, and no keywords are invented. | `agents/agent1_jd_intelligence.py` |
| F18 | **`estimated_line_count` was overwritten** with `len(experience) * 4`, and `page_budget_ok` was never computed (REVIEW M2, partly). [Code] | The real estimate is used, and `page_budget_ok` is set from it. | `pipeline.py` |

### 1.2 LaTeX rendering

| # | Bug | Fix | Files |
|---|---|---|---|
| R1 | **Backslashes in body text printed as `\{}`** (REVIEW H7). `C:\x` typeset as `C:\{}x`. [Verified in PDF text] | Backslashes are now escaped last, through a sentinel, so the braces of `\textbackslash{}` are never escaped again. | `renderer/latex_escaper.py` |
| R2 | **Broken links.** The display escaping was reused as the `\href` target. A `~` (e.g. `example.com/~jane`) ended up as `~{}` in the URL. This was confirmed in the PDF's link annotation. [Verified] | Link targets are now built separately (`href_url_str`, `mailto_str`). TeX-active characters are percent-encoded, and `\# \% \& \_` are kept, since hyperref turns those back into the literal characters. A PDF probe now shows correct targets for `_`, `~`, `{}`, `^`, `$`, `&`, `#` and `%`. | `renderer/latex_escaper.py`, `latex_renderer.py`, `resume.tex.j2` |
| R3 | **A cleared section title gave an empty `\section{}`.** When the user cleared a title in the editor, the template printed an empty heading. [Verified] | Blank titles are dropped, so the default heading is used. | `renderer/latex_escaper.py` |
| R4 | **Header separator glitches.** A missing email still printed `\href{mailto:}`, the separators did not adapt to missing fields, and an empty project tech stack printed `" \| 2024"`. [Code] | The header now uses a Jinja `joiner`, and the project heading has explicit branches for missing tech or dates. | `resume.tex.j2` |
| R5 | **Invalid escape in Jinja literals.** `'AWARDS \& ACHIEVEMENTS'` relies on an invalid unicode escape that is deprecated now and is a hard `TemplateSyntaxError` under `-W error`. [Verified] | Changed to `\\&`. | `resume.tex.j2` |
| R6 | **Concurrent recompiles of one job raced** on the same `resume.tex` and `resume.pdf`. [Code] | Compiles are serialized per job with a lock. | `renderer/latex_renderer.py` |
| R7 | **Stale previews.** After the resume shrank from 2 pages to 1, `page_2.png` was still served. After a failed compile the old images were still shown. [Code] | Old page images are deleted before each compile. | `renderer/latex_renderer.py` |
| R8 | **Wrong error message.** When Tectonic failed and pdflatex was not installed, the error said "No local LaTeX compiler found" instead of showing the real error. [Code] | The Tectonic error is now reported. | `renderer/latex_renderer.py` |

### 1.3 API, security and session

| # | Bug | Fix | Files |
|---|---|---|---|
| S1 | **The owner check from C3 could be bypassed.** `GET /api/v1/jobs/{id}` returned the whole job, including the owner's `session_token`, so anyone with a job id could copy the token and pass the check. It also leaked absolute server file paths. [Verified] | The response now excludes `session_token`, `output_pdf_path` and `output_tex_path`. | `main.py` |
| S2 | **Read endpoints had no owner check.** `GET /jobs/{id}`, `/download/{fmt}` and `/preview/...` served any job's data to anyone. [Verified] | All of them now use the same owner check as `/ast`. Job ids are validated as UUIDs before they are used in a file path (REVIEW L5). | `main.py` |
| S3 | **CORS reflected any origin with credentials** (REVIEW H3). [Code] | There is now an explicit allow-list, configurable through `CORS_ORIGINS`, defaulting to the Vite dev and local origins. | `main.py`, `config.py` |
| S4 | **No upload validation on the server** (REVIEW H4). [Verified] | Uploads are capped at 10 MB (read with a limit) and restricted to `.pdf/.docx/.txt`. Empty files, empty JDs and oversized JD/context text are rejected. All of this happens **before** quota is charged. | `main.py` |
| S5 | **Quota problems** (REVIEW H1, partly). A failed run still used up a generation, and the "resets at midnight" promise was never implemented. [Verified] | Failed runs are refunded with the new `decrement_generation_count`. The count resets on the first request of a new UTC day, in both the local and Supabase paths. | `main.py`, `db/supabase_client.py` |
| S6 | **`/session/status` never set the cookie.** Every call created a new token, so the frontend held a token that never matched the real one (used for feedback). [Verified] | The endpoint now sets a persistent cookie. | `main.py` |
| S7 | **The pipeline could be garbage-collected mid-run.** It was started with a bare `asyncio.create_task` and no reference was kept. [Code] | Background tasks are now held in a set until they finish. | `main.py` |
| S8 | **WebSocket problems** (REVIEW M7). Fire-and-forget sends swallowed errors, dead sockets were never removed, and a client that connected after a failure got `pct: 50` and no error text. [Code] | Sends go through a safe wrapper that removes dead sockets. Cleanup always runs in `finally`. The first message now carries the stage-based percentage and the job's `error_message`. | `main.py` |
| S9 | **No limits on in-memory state.** `local_jobs` grew forever (REVIEW H2, partly), and so did the rate limiter's dictionary. [Code] | The job store keeps at most 500 finished jobs, oldest dropped first. Idle rate-limiter entries are cleaned up. | `db/supabase_client.py`, `main.py` |
| S10 | **pypdfium2 documents were never closed.** On Windows the open handle can block the next recompile from replacing `resume.pdf`. [Code] | Documents are closed explicitly. | `main.py`, `pipeline.py` |

### 1.4 LLM gateway

| # | Bug | Fix | Files |
|---|---|---|---|
| L1 | **Provider fallback didn't work** (REVIEW H6). DeepSeek-pinned calls only tried OpenRouter. DeepSeek-direct was only tried when OpenRouter was not configured at all, and then it was sent the OpenRouter model id `deepseek/deepseek-v4…`, which the DeepSeek API rejects. Groq and OpenAI were never tried, so any OpenRouter error fell straight to the deterministic fallback. [Code] | OpenRouter is tried first, then every other configured provider, each with its own native model id. | `agents/llm_client.py` |

### 1.5 Build and deploy

| # | Bug | Fix | Files |
|---|---|---|---|
| B1 | **Missing dependencies** (REVIEW H5). `pypdfium2` (imported by the parser, pipeline and API) and `Pillow` (needed by `.to_pil()`) were not in `requirements.txt`. [Code] | Both are added. | `backend/requirements.txt` |
| B2 | **No Tectonic in the Docker image.** The auto-download only covers Windows, so the image silently used pdflatex. [Code] | The Dockerfile now installs the static Linux Tectonic binary (pinned `0.15.0`). | `backend/Dockerfile` |

### 1.6 Frontend

| # | Bug | Fix | Files |
|---|---|---|---|
| U1 | **The quota-limit screen never appeared.** `App.tsx` checked `err.message.includes('limit reached')`, but the server's 429 message never contains that text. [Verified by reading both sides] | Added a typed `ApiError` with `status` and `limitReached`. `loadStatus` now also clears the flag, since quota resets and refunds exist. | `lib/api.ts`, `App.tsx` |
| U2 | **Errors showed as `[object Object]`.** FastAPI's array or object `detail` was passed straight to `new Error()`. [Code] | New `extractDetail()` normalizes every `detail` shape. | `lib/api.ts` |
| U3 | **Progress tracking problems.** `onerror`, `onclose` and the watchdog could each start a separate polling loop. Polling gave up after 90 s and showed "Pipeline timed out" while the backend was still working (up to 4 LLM calls × 90 s). A rejected `getJob` after the "done" event left the spinner up forever. [Code] | One `settled` flag and one `finish()` path. `startPolling` can only start once, the timeout is now about 8 minutes, and a failed `getJob` falls back to polling. | `App.tsx` |
| U4 | **Feedback errors were hidden.** `submitFeedback` ignored `res.ok`, so failures showed "Feedback Received!". [Code] | The response status is checked and the error is shown in the form. | `lib/api.ts`, `FeedbackGate.tsx` |
| U5 | **Live editor compile race.** A slow, older compile response could replace the preview of a newer one and clear "Edits Pending" while newer edits were still uncompiled. [Code] | Compile and edit sequence numbers: stale responses are ignored, and "pending" is only cleared when the latest edit has been compiled. | `StepResult.tsx` |
| U6 | **Only page 1 showed at first.** The first preview always showed a single page, even for a 2-page PDF. [Code] | The backend stores `page_count` on the job, and the frontend shows that many pages. | `schemas/job.py`, `pipeline.py`, `StepResult.tsx` |
| U7 | **Failed-compile preview.** After a compile that produced no PDF, the preview requested a page image that doesn't exist (broken image). Turning Auto-Render back on did not compile pending edits. [Code] | A "No preview available" notice is shown instead, and edits made while Auto-Render was off are compiled when it is turned back on. | `ResumePreview.tsx`, `StepResult.tsx` |
| U8 | **Deleted skill categories came back.** `syncSkills` fell back to the old flat fields, so after deleting the last category the deleted skills reappeared in both the editor and the PDF. [Code] | The flat fields are now derived only from the current categories. | `ResumeEditor.tsx` |
| U9 | **Removing "Summary" did not remove it from the PDF.** The template prints the summary at the top whenever "summary" is *not* in the order. [Code] | Removing the section also clears its text. | `ResumeEditor.tsx` |
| U10 | **Custom section key collisions.** A custom section named "Projects" reused the `projects` key, so it rendered twice. Re-using an existing custom name overwrote that section's items. [Code] | Standard keys get a `custom_` prefix, and duplicate names get a numeric suffix. | `ResumeEditor.tsx` |
| U11 | **State mutation in the editor.** The bullet and detail handlers changed objects shared with the previous React state (and with the `job` prop). [Code] | They now use immutable updates. | `ResumeEditor.tsx` |
| U12 | **"Add" buttons pre-filled believable fake credentials**, such as "AWS Certified Solutions Architect / 2024", a CS degree graduating in 2024, "1st Place Hackathon Winner", and "5,000+ daily queries". A user who forgets to edit them ships fake claims. | They now use obviously generic placeholders ("Certification Name", "Degree", "Describe an accomplishment"). | `ResumeEditor.tsx` |
| U13 | **Small display mismatches.** The editor's default summary title ("PROFESSIONAL SUMMARY") differed from the PDF ("SUMMARY"). The default score was 98 where the backend default is 100. The "Free Builds" counter could go negative. | Made consistent, and the counter is clamped at 0. | `ResumeEditor.tsx`, `StepResult.tsx`, `App.tsx` |

---

## 2. Re-checked from the earlier critical pass (C1–C4)

- **C1** (`.gitignore`) — the fix is correct. **Still to do:** `frontend/src/lib/api.ts` is untracked and must be committed, or fresh clones will not build.
- **C2** (escaping) — the fix was correct but incomplete. It also broke valid link targets (see R2) and missed the backslash case (R1). Both are fixed now.
- **C3** (owner check) — could be bypassed through `GET /jobs/{id}`, which leaked the token (S1). Fixed now, and the check now covers all job endpoints (S2).
- **C4** (fabrication) — several fabrication paths were missed (F1, plus the JD keyword fallback in F17 and the editor defaults in U12). Fixed now.

## 3. Not fixed (needs a decision or is out of scope)

| Item | Why it was left |
|---|---|
| **Quota can still be bypassed by clearing cookies** (H1). | A real fix needs accounts or IP/device rate limiting. That is a product decision. |
| **`page_budget` doesn't affect the layout** (M2) and the 95-chars-per-line heuristic (M9). | LaTeX can't be forced to a page count without changing content. The value is informational, and the report now shows the real estimate. |
| **Simulated progress bar** (M8). | A UX choice rather than a bug. Real backend progress is still used whenever it is ahead. |
| **`_extract_json` comment stripping** (M11). | A narrow edge case; changing it risks the JSON recovery path that the agents rely on. |
| **Lower-bound-only version pins** (L7). | Needs a lockfile or `pip-compile` decision. |
| **Dockerfile not build-tested here.** | No Docker in this environment. The Tectonic release URL follows the official naming but was not downloaded. Also, `docker-compose.yml` doesn't build or serve the frontend, so the container is API-only. |
| **`backend/tests/test_refactored_pipeline.py`** (L1) | It is a script with a hard-coded path to a local file, not a test, and pytest never collects it. |
| **Legacy modules** (L2): `agent2_jd_analyzer.py`, `agent3_strategist.py`, `agent4_rewriter.py`, `agent1_parser.parse_resume`. | Dead code, but `test_components.py` still imports `agent3_strategist`, so removing them should be done deliberately. |

## 4. Files changed

**Backend**
- `main.py` — rewritten (S1–S10)
- `config.py` — `CORS_ORIGINS`
- `pipeline.py`
- `db/supabase_client.py`
- `schemas/resume.py`, `schemas/job.py`, `schemas/candidate_360.py`
- `agents/agent1_parser.py`, `agent1_jd_intelligence.py`, `agent2_candidate_profile.py`, `agent3_gap_analysis.py`, `agent4_resume_writer.py`, `agent5_linter.py`, `llm_client.py`
- `renderer/latex_escaper.py`, `latex_renderer.py`, `templates/resume.tex.j2`
- `requirements.txt`, `Dockerfile`
- **New:** `tests/test_bugfixes.py`

**Frontend**
- `src/lib/api.ts`
- `src/App.tsx`
- `src/components/wizard/StepResult.tsx`, `ResumePreview.tsx`, `ResumeEditor.tsx`, `FeedbackGate.tsx`

## Follow-up: DeepSeek-only LLM and Supabase persistence

- **LLM**: `llm_client.py` now talks only to DeepSeek (`deepseek-flash` / `deepseek-v4-pro`, configurable). OpenRouter, Groq, Gemini and OpenAI were removed from code, config, `docker-compose.yml` and `.env.example`. Thinking mode is disabled by default so reasoning tokens don't eat the JSON budget.
- **Supabase (previously listed as "never active", H2) is now wired up**: `supabase` added to `requirements.txt`; `backend/db/schema.sql` creates `beta_sessions`, `resume_jobs` (mirrors `ResumeJob`, including `session_token` and `page_count`) and `feedback_submissions` with RLS on and no policies; the server uses the secret/service-role key (`SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_KEY` still accepted). Job upserts go through an ordered background writer so they don't block the event loop; quota changes use an atomic SQL function. Missing PDFs are rebuilt from the stored AST. `/api/v1/health` reports `llm` and `persistence` mode.
- **Verified** with a fake Supabase client: job, owner check (403 for another session), quota and PDF/preview survive a simulated restart with the output folder deleted. Not yet tested against a real Supabase project or the live DeepSeek API.

