# REVISED: scope and strictness reset (2026-12-04)

**This file overrides `CLAUDE.md`, every doc in `docs/`, the `.claude/agents/`, `.claude/rules/` and `.claude/skills/` files wherever they conflict.** The old specs stay as background. Don't rewrite them to match this file; follow this file.

Why: after 20 of 49 tasks, all of the work has gone into making the replica pixel-accurate and hardening edge cases, and none into tailoring, which is the product. From here on the bar is **"acceptable"**: a user looks at the result and says "yes, that's my resume, tailored, and nothing in it is false." Not pixel-perfect, not exhaustive, not research-grade.

---

## 1. What stays strict (the only non-negotiables)

These are cheap to enforce and they are what the product promises. Everything else in this file is a relaxation.

1. **No fabrication.** Every AI-written claim cites a fact (resume, context text, or confirmed card). A skipped card means "don't claim". Check this with the deterministic tests: `absent` terms and the trap requirement never reach the page.
2. **Locked identity fields.** Tailoring never changes names, titles, companies, dates, degrees, institutions or contacts. One exception, approved by the user on 2026-12-11 (D-87): the **headline** under the name (the title the person presents, e.g. "GenAI Developer") may be set to the posting's exact title when the role is the same, as a pending change the user can reject. Job titles inside experience entries stay locked.
3. **The LLM never writes LaTeX.** Only adapters do.
4. **Tailoring never deletes.** It hides; the user can unhide.
5. **No *silent* text loss.** If extraction can't place some text, the resume goes to `needs_review` with the missing lines listed. That isn't a failure to fix; it's an acceptable outcome. Decorative icons may be dropped with a one-line note.
6. **Basic security:** `user_id` scoping on every query, auth on every route, no secrets or resume text in logs, Tectonic with `--untrusted` and a timeout, real resumes in `corpus/private/` never committed or printed.
7. **Never invent model IDs or API parameters.** Check the provider's docs (one quick lookup, not research).

Anything not on this list is negotiable. When in doubt, choose the simpler option.

---

## 2. Replica: "looks like my resume", not pixel identity

**Acceptable replica** = same page size and page count, same section order, the same kind of font (TeX serif / serif / sans / Calibri-like), similar sizes, similar margins, the same heading style (case, bold, rule or not), the same bullet glyph, and no lost text. Line positions don't need to match the original.

- **Tier A (Jake's)** is done. Don't touch it unless a real resume breaks it.
- **Tier B (generic)** is best effort. Extract the basic style below, render with the generic adapter, and let the user accept it or pick a preset. That's the whole flow.
- **Tier C** goes to the template picker. Don't try to support more layouts.
- **Dropped:** the SSIM scorer, the line-alignment scorer, ±1 pt / ±3 pt tolerances, the calibration loop (coordinate descent, 8 compiles), and template-synthetic Word/other-LaTeX generators.
- **Allowed:** one adjustment pass. If the replica runs to more pages than the original, tighten spacing or margins once and recompile. At most 2 compiles per upload.
- **Style extraction (minimum set):** page size, margins, font family (mapped to one of the 4 fonts), base size, name size, heading case / bold / rule, bullet glyph, line spread. For everything else (colours, link styling, per-row slot styling, entry and section gaps, skills separators), use the preset's default. Approximations are fine.
- Thresholds are plain named constants with a short comment. No "recorded source" or calibration study is needed for each one.

## 3. Fonts: four, no more

Active set: **Latin Modern Roman** (TeX resumes), **Liberation Serif** (Times-like), **Liberation Sans** (Arial/Helvetica-like), **Carlito** (Calibri). Any other PDF font maps to the nearest of these four by class (serif → Liberation Serif, sans → Liberation Sans, mono → Liberation Sans), and the review screen says "font substituted".

- Don't add fonts. Don't delete the other bundled fonts either; just don't use them in new code, the style panel or the mapper.
- No optical sizes and no small-caps work beyond what Jake's already does. If a style can't be produced, drop that style feature quietly and use the plain face.

## 4. Licences and dependencies: one line, no research

- Use well-known libraries under MIT, BSD, Apache or ISC licences. Don't use GPL/AGPL packages (PyMuPDF stays excluded). That's the whole check: no licence reading or audits, and no new entries in `DECISIONS.md` about licences.
- The existing font licence/sha256 test stays as it is. Don't extend it.

## 5. LaTeX code pane and sandbox: freeze

- **The code pane is read-only in v1.** It shows the generated `.tex` and scrolls to the selected node. Users who want to hand-edit LaTeX export the `.tex`.
- **Freeze** `compile/scan.py` and `docmodel/rawtex.py` as they are. No more bypass hunting, no new allow-list entries, no new tests for exotic TeX tricks.
- The real protection is the OS sandbox in M5: a container with no network, a read-only filesystem and a non-root user.

## 6. Tailoring (M3): keep the guarantees, drop the machinery

Keep: fact extraction with anchoring, JD analysis, the claim map with `guard_claims`, up to 5 skippable cards, edit ops with cites, verification, a fit check and the gap note.

Simplify:

- **No LangGraph Postgres checkpointer or interrupts are required.** A two-job split is acceptable: the *plan* job saves its cards to the DB, the user answers, then the *tailor* job runs. Use LangGraph only if it's genuinely simpler.
- **Verification:** deterministic checks (numbers not inflated, no new employers or dates, no absent terms), plus one LLM support check. If an edit fails, **use the original text**. There's no fix-and-retry loop.
- **Fit:** one tighten pass, then hide the lowest-value bullets. Orphan detection is optional.
- **Writing-rules linter:** only the E-level rules that catch real problems (placeholders, first-person, broken numbers). Warnings are optional.
- **`EQUIVALENTS` table:** a small seed (about 20 obvious pairs). Grow it when a real case needs a pair.
- **Dropped for v1:** the cross-family audit judge (O-03), the 100 hand-labelled judge-validation pairs, Langfuse/OpenTelemetry tracing, and the 10% sampled audits. Keep `llm_calls` metadata and cost, which already exist.
- **Held-out cases:** 5, not 10. Write them before prompt tuning, as before.

## 7. Studio (M4): the useful 80%

Build: the flow screens, a PDF preview with a click-to-select overlay, drag to reorder (bullets within their entry, entries within their section, whole sections), click-to-edit text and fields, hide/unhide, change list with accept/reject and accept-all, undo/redo via versions, and export of the PDF and `.tex`.

Style panel: font (the 4), base size, margins, spacing (compact / normal / relaxed), and template switch. Nothing else.

Later, not v1: editable code pane, Overleaf zip, pins, the suggestions panel, the keyboard drag sensor, screen-reader overlay labels, and promote-to-base. Keep the stale-compile guard (never let an older compile overwrite a newer preview); it's cheap and v1 was bitten by it.

## 8. New gates (acceptable numbers)

**Gate M2.** Run on the 24 real resumes plus the existing synthetic set:
- No resume crashes ingest.
- Text: either all of it is placed, or the resume goes to `needs_review` with the missing lines listed. Silent loss: 0.
- Page count matches the original on at least 80%.
- Ingest p50 is at most 30 s.
- The user eyeballs an HTML side-by-side report (original vs replica PNGs) for 10 resumes and calls at least 7 acceptable.

Line tolerance and SSIM may be printed in the report but are **not** gates.

**Gate M3.** On 5 held-out cases plus the 3 dev cases:
- `fabrications = 0`, `trap_hits = 0`, `locked_drift = 0` (deterministic checks only).
- Page count unchanged on at least 80% of runs.
- p50 at most 90 s.
- Mean cost at most $0.10.
- The user reads 3 outputs and says they're usable.

**Gate M4.** The full journey works end to end on the 3 seed cases, and a stale compile never overwrites a newer one (tested).

**Gate M5.** At least 70% of beta users accept their replica or a preset without complaint, and there are no fabrication reports.

## 9. Revised remaining roadmap

These replace the unchecked tasks in `docs/ROADMAP.md`.

**M2 (finish fast)**
- **M2-T5r** Minimal style extraction (section 2) and the 4-font mapper with substitution notes.
- **M2-T6r** The one-pass page-count adjustment (at most 2 compiles) and the HTML side-by-side report (original vs replica PNGs, page counts, missing lines). No scorer.
- **M2-T7r** The review flow API: `ready` / `needs_review` / `unsupported`, accept, pick template.
- **M2-T8r** `make eval-replica`: run the corpus, print the Gate M2 table and write the HTML report. Record the results, then move on.

**M3:** T1 extend the existing ModelPort only as needed · T2 facts · T3 JD analysis · T4 small linter + canon · T5 claim map + `guard_claims` + small `EQUIVALENTS` seed · T6 plan/cards/tailor jobs + cards API · T6b 5 held-out cases · T7 edits · T8 verify (original text on failure) · T9 fit · T10 gap note, saved answers, simple daily quota · T11 `make eval-tailor` with the deterministic checks.

**M4:** T1 flow screens · T2 preview + overlay + stale guard · T3 drag reorder · T4 inline editors · T5 read-only code pane · T6 minimal style panel + template picker · T7 change list + gap note panel · T8 undo/redo + export (PDF, `.tex`).

**M5:** T1 hardening: the Tectonic container sandbox, upload rate limit and the delete-everything test · T2 deploy · T3 beta.

---

## 10. How to work (process changes)

- **Undecided details:** pick the simplest sensible default, write it as a one-to-three-line entry in `DECISIONS.md`, and continue. Stop and ask only for: anything touching section 1, an irreversible DB schema choice, anything that costs money, or deleting user data.
- **Context:** don't read all of `docs/` or all of `DECISIONS.md` at the start of a task. Read this file, the relevant section of one spec, and grep `DECISIONS.md` for the D-ids you need.
- **Reviews:**
  - At most **one** reviewer pass per PR, and only when the PR touches section 1 (use `truth-auditor` for tailoring, prompts and edit ops).
  - `fidelity-reviewer` runs **once at the end of M2**, not per task. `code-reviewer` is optional.
  - **At most one fix round.** Fix only real bugs that a normal user would plausibly hit.
  - Exotic edge cases (odd Unicode, letter-spaced roman numerals, TeX escape tricks, rare PDF producers) go in `docs/KNOWN_LIMITS.md` as one line each. Don't fix or test them.
- **Tests:** a happy path and one failure path per feature, plus tests for section 1 items. Don't write allow/reject pairs for every rule. Don't add tests for inputs no real resume has produced. Don't weaken existing tests; just don't extend them for edge cases.
- **Batch work:** one PR may complete several small tasks. Tick them all.
- **Docs:** don't update the long spec docs for each change. A short `DECISIONS.md` line is enough. Update `API.md` and `DATA_MODEL.md` only when the contract or schema really changes.
- **Done means it works.** When a task meets its (lenient) done-condition, stop polishing and go to the next one.
