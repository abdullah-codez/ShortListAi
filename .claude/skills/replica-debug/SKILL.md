---
name: replica-debug
description: Diagnose why a resume replica fails or scores low (wrong tier, dropped text, misplaced lines, spacing drift, font substitution) for a corpus item or an uploaded resume. Use when a replica looks wrong, fails the coverage gate, or regresses in make eval-replica.
argument-hint: "[corpus-item-id or resume-id]"
---

# Debug a replica: $ARGUMENTS

Never open or print files in `corpus/private/`. Work from the eval runner's reports, which hold metrics, line ids and rendered images.

1. **Reproduce:** `make eval-replica ARGS="--only $ARGUMENTS --report-html"`. Open the generated report in `backend/evals/reports/`.
2. **Localise the failure,** in this order:
   1. **Tier:** is the tier or adapter wrong? Check the fingerprint feature scores in the report.
   2. **Coverage:** are any lines unplaced? List their ids and roles.
   3. **Structure:** are lines placed in the wrong node kind (role confusion)? Compare the role and confidence per line.
   4. **Style:** which `StyleSpec` fields differ most from what the image shows? Use the per-line `dy` and `dx` plot: a constant `dy` points to margins, a growing `dy` to spacing or `line_spread`, and per-role offsets to heading or entry gaps.
   5. **Fonts:** was a `closest` substitution used? Check the font name against `fonts.yaml`.
3. **Fix at the right layer:** tiering rule, role rule, style measurement, font mapping or adapter. Never special-case a single corpus item id.
4. **Prove it.** Add a synthetic regression test that reproduces the pattern, without copying real content. Then rerun the full `make eval-replica` and confirm there's no regression elsewhere.
5. **Report:** root cause, fix, and metrics before and after.
