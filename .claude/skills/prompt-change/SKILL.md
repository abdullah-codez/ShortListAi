---
name: prompt-change
description: Change an LLM prompt safely by creating a new prompt version, running tailoring evals against the baseline and pinning only if it doesn't regress. Use for any edit to files in backend/prompts/ or to a prompt's output schema.
disable-model-invocation: true
argument-hint: "[prompt-name] [what to change and why]"
---

# Change prompt `$0`

Rules: `docs/LLM.md` → Prompts. Hard rules: `docs/TAILORING_PIPELINE.md` → Prompt contracts.

1. **Find the evidence.** Identify the failing traces or eval items that motivate the change. Write the hypothesis in one sentence ("the writer adds JD terms with only adjacent matches because …").
2. **New version file.** Copy the highest `backend/prompts/$0.v<N>.md` to `v<N+1>`, update `version` in the front matter, and make the change. Keep the four hard rules word for word.
3. **Schema changes:** if the output schema changes, update the Pydantic model first, run `make types`, and update `docs/TAILORING_PIPELINE.md`.
4. **Evaluate:**
   - `make eval-tailor ARGS="--split dev --prompt $0=v<N+1>"` while iterating;
   - then `make eval-tailor ARGS="--split heldout --prompt $0=v<N+1>"` once.
5. **Decide:**
   - `fabrications`, `trap_hits`, `locked_drift` and `rule_errors` must stay 0;
   - coverage and fit must not drop;
   - cost must stay within `docs/LLM.md`.
   If all hold, pin `v<N+1>` in `llm/pins.yaml`. Otherwise keep the old pin and report what you learned.
6. **Review:** use the `truth-auditor` subagent on the diff and the eval report.
7. **Report:** hypothesis, change, metrics before and after, and the pin decision.
