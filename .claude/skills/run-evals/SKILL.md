---
name: run-evals
description: Run the replica and/or tailoring eval suites, compare them with the baselines and summarise regressions. Use before merging changes to replica, adapters, tailor, llm, rules or prompts, or when the user asks how quality looks.
argument-hint: "[replica|tailor|all] [--split dev|heldout]"
---

# Run evals: $ARGUMENTS

Metric definitions and gates: `docs/TESTING.md`.

1. **Run:**
   - replica: `make eval-replica`
   - tailor: `make eval-tailor ARGS="--split dev"` (use `heldout` only for gate decisions)
   - all: both
   Tailoring evals cost money (real model calls). Report the estimated cost before running the held-out split.
2. **Compare** each metric with `backend/evals/baselines/*.json`. Print a table: metric, baseline, now, delta, gate.
3. **Explain regressions:** list the item ids that newly fail, with one line each on how they fail (from the report, never document text). Suggest `/replica-debug` or `/prompt-change` as the next step.
4. **Never update a baseline** unless the user explicitly asks. Then use `--update-baseline` and show the before/after diff.
