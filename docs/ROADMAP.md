# Roadmap

Work proceeds **in order**. A milestone is done only when its gate passes and the gate result has been recorded under that milestone. Tick a task's box (`- [x]`) in the same change that completes it. Use `/next-task` to pick up work.

Each task lists **Done when**. If a task needs a decision that isn't in `DECISIONS.md`, follow REVISED.md §10 (pick a simple default and log it). REVISED.md §8 and §9 replace the unchecked tasks and gates below.

---

## M0: Foundations and corpora

- [x] **M0-T1 Repo bootstrap.** Create the layout in `ARCHITECTURE.md`. Backend: `pyproject.toml` (uv, Python 3.12, ruff, mypy, pytest, import-linter contracts for the dependency direction). Web: Vite React TS, Tailwind, Vitest, ESLint. `infra/docker-compose.yml` with Postgres 16. Every `Makefile` target runs (on empty code where needed).
  *Done when:* `make setup lint typecheck test` passes on a fresh clone.
- [x] **M0-T2 CI.** GitHub Actions for lint, typecheck, unit and integration (Postgres service). The eval workflow is a stub. The Postgres service must have the auth shim applied (D-35), Tectonic must be on `PATH`, and the job sets `SHORTLIST_REQUIRE_SERVICES=1` so integration tests fail instead of skipping. CI also checks that `make types` leaves no diff. The eval workflow must report the stubs' "NOT IMPLEMENTED" as *not run*, never as a passed gate.
  *Done when:* CI is green on a PR.
- [x] **M0-T3 Port from v1.** Port the rows marked **M0-T3** in `MIGRATION_FROM_V1.md` → "Port", each with its tests: `adapters/escape.py`; the Tectonic invocation in `compile/tectonic.py` (no worker loop yet); `fix_broken_ligatures` and the heading-synonym table in `replica/pdfread.py`; the symbol-aware matcher and canonical spellings in `rules/canon.py`; the linter's raw patterns in `rules/linter.py`; `ApiError` and `extractDetail()` (now `parseErrorBody()`) in `web/src/api/client.ts`. The other rows are ported in the tasks named in their "When" column (D-27). The S10 and F9 tests moved to M1-T4 and M1-T6 (D-42).
  *Done when:* every ported module has tests that cover the v1 bug fixes listed for it.
- [x] **M0-T4 Corpus tooling.** Manifest and case schemas (`TESTING.md`) with validators; a `corpus/README.md` explaining consent and the private folder; `evals/synth.py` skeleton.
  *Done when:* the validators run in CI on the committed manifests.
- [x] **M0-T5 Seed tailoring cases.** Convert the 3 v1 MANUAL_TEST candidates into case YAML, with claim sheets, absent lists and one trap requirement each. All three are `split: dev` (D-29). Resumes are plain text for now (D-28). Drop the v1 verification checklists; show the drafted trap requirements to the user for review before committing. Candidate 3's absent list includes Kubernetes and vector-database partitioning, with scripted answers that skip both (D-31).
  *Done when:* the 3 cases validate and the user has approved the trap requirements.
- [x] **M0-T6 Ask the user for corpus PDFs.** Request about 50 consented real resumes (mix in `TESTING.md`). Don't block later tasks on this; synthetic data covers M1. *Asked 2026-11-27: the user has none; corpus is synthetic only, never scraped (D-48).*

**Gate M0:** CI green; seed cases committed; the user has been asked for the corpus.
*Gate M0 met 2026-11-27:* CI green on PR #1 (run 45941704901: 381 backend tests passed, none skipped, 8 expected failures; 19 web tests). Seed cases c1–c3 are committed (D-47). The user was asked for a corpus and has none, so it is synthetic only (D-48).

---

## M1: Document model, Jake's adapter, compile

- [x] **M1-T1 `docmodel`.** The Pydantic models from `DOCUMENT_MODEL.md`; `validate.py` (every edit-op and studio-op rule); `apply.py`; `diff.py`; JSON Schema export; `make types` generates `web/src/api/types.gen.ts`. Convert the seed-case resumes from `.txt` to `.tree.json` and repoint the cases (D-28). Extend the corpus validator's absent-term check to `.tree.json` plain text first; it fails closed until then (D-46).
  *Done when:* one allow and one reject unit test per rule, and the seed cases validate against the tree schema.
- [x] **M1-T2 Fonts bundle.** `backend/fonts/` with an initial set: Latin Modern Roman, XCharter, Carlito, Caladea, Liberation Sans/Serif/Mono, Lato, Source Sans 3. `fonts.yaml` records each file's licence (checked; OFL or Apache, plus GUST and Bitstream Charter per D-51) and sha256.
  *Done when:* a test asserts every listed file exists and has a permitted licence.
- [x] **M1-T3 Jake's adapter: render.** A Jinja2 template reproducing Jake's resume, driven by `StyleSpec` + `adapter_params`; markers; escaping (uses `adapters/escape.py` from M0-T3). Port the v1 template here: rewrite `resume.tex.j2`, keeping its Jake's macros and `joiner` header separators, with tests for R4 and R5 (`MIGRATION_FROM_V1.md`). Make sure TeX input ligatures (`--`, ` `` `, `''`, `'` → `’`) can't change identity text such as "O'Brien" (check with `identity_roundtrip`).
  *Done when:* golden tests pass, and the canonical Jake's sample renders visually identical to the Overleaf original (SSIM ≥ 0.99).
- [x] **M1-T4 Compile worker.** Builds on the M0-T3 `compile/tectonic.py` port. `tectonic --untrusted --synctex`; timeouts and limits (`SECURITY.md`); page PNGs via pypdfium2, closing every document explicitly (v1 bug S10, D-42); output upload; `jobs(kind=compile)` loop. Run Tectonic with a minimal `env=` that sets `TECTONIC_UNTRUSTED_MODE=1` and passes no secrets. PDFs differ between identical compiles (the `/ID` entry), so goldens and caches must not compare raw PDF bytes. Treat `CompileFailed.message`/`log_tail` as user content (never logged). The pre-compile primitive scan must land before `raw` nodes reach `compile_tex`.
  *Done when:* integration tests cover success, timeout, a LaTeX error with the line reported, and the forbidden-primitive scan.
- [x] **M1-T5 Layout map spike.** Done with the `zref-savepos` fallback (D-56), not SyncTeX. Originally: parse `.synctex.gz` to map each marker line to page boxes. SyncTeX output names the per-compile temp path, so compiles aren't byte-reproducible: never key on that path or cache by PDF hash. If SyncTeX boxes turn out unreliable for one-line nodes, implement the `zref-savepos` fallback (record positions at `%@begin`/`%@end`) and record the choice in `DECISIONS.md`.
  *Done when:* every node in 20 synthetic docs has boxes within 2 pt of the PDF text bbox.
- [x] **M1-T6 `pdfread`.** `PageModel` from pdfplumber (`REPLICA_ENGINE.md` §1), including links, wiring in the `fix_broken_ligatures` kerning fix and heading synonyms ported in M0-T3. Includes the v1 F9 test: short items such as "Chess" survive (D-42). Gate the kerning join on the glyph x-gap (`REPLICA_ENGINE.md` §1) and turn the known-limit `xfail` cases in `test_pdfread_port.py` into passing tests. Extend the corpus validator's absent-term check to manifest-id case resumes (D-46). Repair mis-decoded cp1252 text before it reaches `escape_latex` (U+0080-U+009F would otherwise fail the compile, and U+0085 would become a space instead of an ellipsis). Widen heading normalisation: letter-spaced ("E X P E R I E N C E"), roman numerals, "(cont.)", leading bullets or dashes.
  *Done when:* unit tests on synthetic PDFs pass.
- [x] **M1-T7 Jake's extract + fingerprint.** `PageModel` → tree + style for Jake's-family PDFs.
  *Done when:* on synthetic Jake's PDFs, the tree equals the ground truth and the style is within tolerance.
- [x] **M1-T8 Jake's parse.** Code-pane parser with raw-node fallback and parse-error rejection. Normalise CRLF to LF before building nodes: raw LaTeX may hold only newline line breaks (D-53). Drop comments before building raw nodes, which can't hold them (D-55).
  *Done when:* stability holds for 100% of synthetic docs, and raw/rejection tests pass.
- [x] **M1-T9 Synthetic generator.** `evals/synth.py` for the Jake's adapter: random trees, style variations, render, plus ground truth.
- [x] **M1-T10 Minimal API + DB.** Migrations for every table in `DATA_MODEL.md`; auth; `POST/GET /resumes`; `GET/PATCH /documents`; compile events over WebSocket. Ingest runs replica only, for Tier A Jake's. Re-implement the v1 `main.py` patterns here (upload validation before quota, CORS allow-list, WebSocket safe-send with dead-socket cleanup, background-task references), with tests for S3, S4, S7 and S8. Call `configure_logging()` in the API and route stdlib logging (uvicorn, psycopg) through structlog.

**Gate M1:** `identity_roundtrip = 1.0` and `code_stable = 1.0` on synthetic Jake's; layout-map test passes; record the results here.
  *Results (2026-11-28):* on the 20 committed synthetic items (`synth-jakes-0-*`): `identity_roundtrip = 1.000`, `code_stable = 1.000`, extracted tree equal to the ground truth in 20/20; the layout-map gate (20 documents) passes. Real-world fidelity is unmeasured: the corpus is synthetic only (D-48). With M1-T10, an uploaded synthetic Jake's PDF goes through the API to a compiled, editable base document (`tests/integration/test_api_flow.py`). **Gate M1 passed.**

---

## M2: Replica engine

- [x] **M2-T1 Tiering** (`REPLICA_ENGINE.md` §2): rules plus multi-column detection. Tune the thresholds on the corpus. *Done on the 24 real resumes (D-62): icon-font glyphs no longer trigger C (the icon-font name list is a name-based allow-list, not measured; icons over 2% of glyphs still give C); thresholds otherwise unchanged. Template-synthetic multi-column positives arrive with M2-T9.*
- [x] **M2-T2 Generic adapter:** `shortlist-generic.cls` + template driven entirely by `StyleSpec` (every field has an effect), plus 2 presets. *D-63.*
- [x] **M2-T3 Generic content extraction:** role rules, tree assembly and the coverage gate. *D-64; icon-glyph counts are in the report, private-use characters in node text fail the gate.* *Also: the gate reports "N icon glyphs not reproduced" from `Page.icon_glyphs` (D-62), and icon fonts that do have a ToUnicode map arrive as private-use characters (U+E000-F8FF), which extraction must keep out of nodes or report, never emit as text.*
- [x] **M2-T4 Minimal ModelPort** (DeepSeek, structured output, retries, `llm_calls`) and the `replica_roles` prompt v1, for ambiguous lines only. *D-65. Verified against DeepSeek's docs, not memory. No live call was made (no key in this environment); tests use a mocked transport and `FakeModelPort`.*
- [x] **M2-T5 Style extraction** (§4) and the font mapper (§5) with substitution reporting. *D-66.*
- [x] **M2-T5r** Minimal style extraction (REVISED.md §2) and the 4-font mapper with substitution notes. *D-69; the fuller extraction from M2-T5 stays (it is a superset of the minimum).*
- [x] **M2-T6r** The one-pass page-count adjustment (at most 2 compiles) and the HTML side-by-side report (original vs replica PNGs, page counts, missing lines). No scorer. *`replica/build.py`, `replica/report.py`; no new decision beyond REVISED.md §2.*
- [x] **M2-T7r** The review flow API: `ready` / `needs_review` / `unsupported`, accept, pick template. *D-70.*
- [x] **M2-T8r** `make eval-replica`: run the corpus, print the Gate M2 table and write the HTML report. Record the results, then move on. *`backend/evals/replica.py`; results recorded under Gate M2 below. The CI eval workflow is unchanged: with no Tectonic there, the runner reports NOT RUN as before.*

**Gate M2** (REVISED.md §8). Run on the 24 real resumes plus the existing synthetic set:
- No resume crashes ingest.
- Text: either all of it is placed, or the resume goes to `needs_review` with the missing lines listed. Silent loss: 0.
- Page count matches the original on at least 80%.
- Ingest p50 is at most 30 s.
- The user eyeballs an HTML side-by-side report (original vs replica PNGs) for 10 resumes and calls at least 7 acceptable.

Line tolerance and SSIM may be printed in the report but are **not** gates.

*Result (2026-12-04, `make eval-replica`, after the D-71 fixes; 20 synthetic + 24 real): crashes 0; silent text loss 0; extra text in replicas 0; page count matches 100% of the replicas that compiled; ingest p50 8.6 s (real resumes 9.4 s, measured while another run shared the CPU). Statuses: 41 ready, 3 needs_review (a prose document with no headings and 42 lines unplaced; two resumes with a Greek letter Latin Modern lacks, so the replica can't be built). The eyeball check (7 of 10 acceptable) is for the user: `backend/evals/reports/replica.html`.*

---

## M3: Tailoring

- [x] **M3-T1** Extend the existing ModelPort only as needed. *Nothing needed yet; the M2-T4 port covers it.*
- [x] **M3-T2** Facts: `extract_facts` + anchoring; context facts. *`tailor/facts.py`, prompt `extract_facts` v1 (D-72). Storing facts lands with the plan job (T6).*
- [x] **M3-T3** JD analysis. *`tailor/jd.py`, prompt `analyze_jd` v1.*
- [x] **M3-T4** Small linter + `canon`. *`rules/linter.py::lint_bullet`, `canon.EQUIVALENTS` (23 pairs).*
- [x] **M3-T5** Claim map + `guard_claims` + a small `EQUIVALENTS` seed (about 20 pairs). *`tailor/claim_map.py`, prompt `claim_map` v1 (D-73).*
- [x] **M3-T6** Plan / cards / tailor jobs + cards API. *`tailor/runner.py`, `api/routes/tailor.py`, `api/routes/profile.py` (D-73). The write stage lands with T7..T10.*
- [x] **M3-T6b** 5 held-out cases (written before prompt tuning). *`corpus/tailoring/cases/h1..h5`: student, career changer, senior, bootcamp, junior data scientist; all `split: heldout`, frozen, validated by `python -m evals.corpus`. Not to be used while iterating on prompts (D-29).*
- [x] **M3-T7** Edits. *`tailor/edits.py`, prompt `tailor_edits` v1: the model proposes, `vet()` and `docmodel` decide (D-74).*
- [x] **M3-T8** Verify (original text on failure). *`tailor/checks.py` (numbers, skills, drift, rules) + `verify_support` v1; an op that fails is dropped.*
- [x] **M3-T9** Fit. *`tailor/fit.py`, prompt `tailor_tighten` v1: one tighten pass, then up to 6 hides.*
- [x] **M3-T10** Gap note, saved answers, simple daily quota. *`tailor/summary.py`; saved answers and quota landed with T6.*
- [x] **M3-T11** `make eval-tailor` with the deterministic checks. *`evals/tailor.py`; it calls the real model only with `--live` (it costs money). Gate M3 result below.*

**Gate M3** (REVISED.md §8). On 5 held-out cases plus the 3 dev cases:
- `fabrications = 0`, `trap_hits = 0`, `locked_drift = 0` (deterministic checks only).
- Page count unchanged on at least 80% of runs.
- p50 at most 90 s.
- Mean cost at most $0.10.
- The user reads 3 outputs and says they're usable.

*Result, real DeepSeek model, 2026-12-04, 8 cases (3 dev, 5 held-out run once at the end):* fabrications 0, trap_hits 0, locked_drift 0, rule_errors 0, errors 0; page count unchanged 8/8; p50 24 s; mean cost $0.005 per run (about $0.35 spent on the whole tuning session). Expectations 7/8: dev case c3 flips between runs (its LangGraph expectation passed in 3 of 4 runs); all 5 held-out cases met their expectations. Edits are conservative (0 to 5 per run): most gains are skill-row additions, reordering and wording that mirrors the posting. Reading 3 outputs: pending the user (`backend/evals/reports/tailor.md` after `make eval-tailor ARGS=--live`).

---

## M4: Web app and studio

- [x] **M4-T1** Flow screens. *`web/src/flow/`: Home, Review, JdForm, Progress, Cards (yes / no / something else with a note, skip, skip all), TokenGate.*
- [x] **M4-T2** Preview + overlay + stale guard. *`studio/Preview.tsx`, `stale.ts` (tested: an older compile never replaces a newer preview).*
- [x] **M4-T3** Drag reorder. *`studio/Outline.tsx` (dnd-kit): bullets in an entry, entries in a section, sections.*
- [x] **M4-T4** Inline editors. *Click text to edit; hide / show per node.*
- [x] **M4-T5** Read-only code pane.
- [x] **M4-T6** Minimal style panel + template picker. *Font, size, margins, spacing, template.*
- [x] **M4-T7** Change list + gap note panel. *Keep / undo each change, accept all.*
- [x] **M4-T8** Undo/redo + export (PDF, `.tex`). *Undo and redo are `revert` versions.*

**Gate M4** (REVISED.md §8). The full journey works end to end on the 3 seed cases, and a stale compile never overwrites a newer one (tested).

---

## M5: Beta

- [x] **M5-T1** Hardening: the Tectonic container sandbox, upload rate limit and the delete-everything test. (D-84: `infra/compiler.Dockerfile` with a baked bundle and CI's sandbox check; `DELETE /resumes/{id}`; the rate limit was D-61.)
- [ ] **M5-T2** Deploy.
- [ ] **M5-T3** Beta.

**Gate M5** (REVISED.md §8). At least 70% of beta users accept their replica or a preset without complaint, and there are no fabrication reports.

---

## After v1 (needs decisions first)

These are not to be started without an entry in `DECISIONS.md`: batch mode (many JDs per run), in-browser compile (BusyTeX), `.tex` and `.docx` upload, cover letters.
