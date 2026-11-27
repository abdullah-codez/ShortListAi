# Migrating from v1

v1 (the 4-agent pipeline: `REVIEW.md`, `IMPLEMENTATION.md`, `REPORTFIX.md`) is frozen at tag `v1-final`. **Don't copy v1 code wholesale.** Port only what's listed under "Port", one item at a time, in the task named in its "When" column (D-27). Each ported file gets a header comment `# Ported from v1 <path>@v1-final` and tests covering the bug fixes named below.

## Where v1 lives

v1 and v2 share one GitHub repo, `abdullah-codez/ShortListAi` (D-26):

| Ref | Contents |
| --- | --- |
| `main` | **v2** (this codebase). Its first v2 commit sits on top of `v1-final` and removes every v1 file. Everything below that commit in `git log` is v1 history |
| tag `v1-final`, branch `v1` | **v1**, frozen. No new commits |

The local v1 clone is at `D:\Github Projects\ATS_Resume`. It is **read-only**: read it when porting, never edit it. Read port sources at the tag (`git -C "D:\Github Projects\ATS_Resume" show v1-final:<path>`) so later local changes there can't leak in. You can also read them from this repo with `git show v1-final:<path>`. If neither is available, ask the user. Don't reconstruct v1 code from these notes.

## Port

| v1 source | Goes to | When | Keep | Bug fixes the tests must cover |
| --- | --- | --- | --- | --- |
| `backend/renderer/latex_escaper.py` | `adapters/escape.py` | M0-T3 ✓ | `escape_latex_str` → `escape_latex`, `href_url_str` → `href_target`, display escaping → `href_display`, `mailto_str` → `mailto_target`. Scheme policy is D-39. `sanitize_section_token` isn't ported: v2 escapes section titles like any other text | R1 backslash sentinel (`C:\x` renders as `C:\x`); R2 link targets (`_ ~ { } ^ $ & # %`); C2 escaping of every URL |
| `backend/renderer/latex_renderer.py` | `compile/tectonic.py` | M0-T3 ✓ (the worker loop, page images and S10 come in M1-T4, D-42) | Tectonic invocation and real error reporting. The per-job lock and stale-image cleanup are replaced by a fresh directory per compile (D-41). Explicit pypdfium2 close comes with page images in M1-T4 | R6, R7, R8 (M0-T3); S10 (M1-T4). Also **add** `--untrusted` (not in v1) |
| `backend/agents/agent1_parser.py` | `replica/pdfread.py` | M0-T3 ✓ (wired into `PageModel` in M1-T6) | `fix_broken_ligatures` (fixed version; repairs kerning splits); the section-heading synonym table, including F8's custom headings. Coursework headings map to `custom` (D-40) | F10 (no "CPython"/"FKennedy"/"Bfor"), F8 (M0-T3); F9, short list items like "Chess" kept (M1-T6, D-42) |
| `backend/agents/agent1_jd_intelligence.py` | `rules/canon.py` | M0-T3 ✓ | Symbol-aware word-boundary matcher | F17 (`C++` matches; "intern" doesn't match "internal"; no invented keywords) |
| `backend/agents/agent5_linter.py` | `rules/linter.py`, `rules/canon.py` | M0-T3 ✓ (the full linter comes in M3-T4) | Pronoun, weak-verb, adverb and canonical-spelling patterns; month-period regex. Ported as detectors only: v2 never auto-fixes user text or rewrites dates | F14 (GitHub rule in skills only), F15 (`I/O` isn't a pronoun), F16 (`MM-YYYY` not a range; May/Jun/Jul included) |
| `frontend/src/lib/api.ts` | `web/src/api/client.ts` | M0-T3 ✓ | Typed `ApiError` (with the generated `ErrorCode`, null when the server sent none); `extractDetail()` → `parseErrorBody()` for FastAPI error shapes and the v2 envelope | U1, U2 |
| `MANUAL_TEST.md` | `corpus/tailoring/` | M0-T5 | The JD and the three candidates → case YAML. **Not** the verification checklists (D-31) | — |
| `backend/renderer/templates/resume.tex.j2` | `adapters/jakes/template.tex.j2` (rewrite) | M1-T3 ✓ | Jake's macro definitions, the `joiner`-based header separators | R4 (no empty `\href{mailto:}`), R5 (`\\&` in Jinja literals). Add markers and StyleSpec parameters fresh |
| `backend/main.py` | `api/` (re-implement the patterns, not the file) | M1-T10 | Upload validation before quota, CORS allow-list, WebSocket safe-send with dead-socket cleanup, keeping references to background tasks | S3, S4, S7, S8 |
| `frontend` Tailwind config (`frontend/tailwind.config.js`) | `web/tailwind.config.ts` | M4-T1 | Theme tokens, if O-09 confirms | — |
| `frontend/src/components/wizard/StepResult.tsx` | `web/src/studio/` (pattern only) | M4-T2 | Compile sequence numbers; ignore stale responses | U5 |

## Don't port

| v1 piece | Reason |
| --- | --- |
| The 4-agent pipeline (`agent1_jd_intelligence`, `agent2_candidate_profile`, `agent3_gap_analysis`, `agent4_resume_writer`), its prompts and `pipeline.py` | Replaced by the ingest and tailor graphs and edit ops |
| Every deterministic "fallback" that builds resume content with regex | Violates "fail loudly" and caused the fabrication bugs (C4, F1) |
| Legacy agents (`agent2_jd_analyzer`, `agent3_strategist`, `agent4_rewriter`, `parse_resume`) | Dead code |
| `renderer/page_budget.py` and the 95-chars-per-line estimate | Replaced by measuring the compiled PDF |
| The self-computed ATS score | Replaced by the coverage line and checks |
| Aggressive/moderate/conservative stretch modes | Replaced by the claim map + cards |
| The `MANUAL_TEST.md` verification checklists | They reward stretch modes and placeholders that v2 forbids (D-09, D-23, D-31) |
| `db/supabase_client.py`, the in-memory stores, the beta session-cookie quota | Replaced by `store/` with auth and the SQL quota |
| `llm_client.py` and `_extract_json` heuristics | Replaced by `ModelPort` with schema validation and a repair retry |
| `Dockerfile`, `docker-compose.yml` | Rewritten per process in `infra/` |
| `test_refactored_pipeline.py`, `test_components.py` | They test removed code |

## Reference only

`GUIDELINES.md` is condensed into `WRITING_RULES.md`. `OVERVIEW.md` and `README.md` describe v1 and are superseded by this `docs/` folder.
