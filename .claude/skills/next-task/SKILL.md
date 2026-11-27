---
name: next-task
description: Pick up the next unchecked roadmap task, plan it against the specs, implement it with tests, and tick it off. Use when the user says "next task", "continue the roadmap", or "what should we build next".
disable-model-invocation: true
argument-hint: "[task-id, optional e.g. M1-T3]"
---

# Next roadmap task

1. **Choose the task.** If `$ARGUMENTS` names a task id, use it. Otherwise open `docs/ROADMAP.md` and take the first unchecked task in the earliest milestone whose gate isn't recorded as passed. Never skip ahead to a later milestone.
2. **Load context.** Read the spec sections the task references, plus `docs/DECISIONS.md`. Read only the code you need.
3. **Check for gaps.** List every choice the task needs that the specs and decisions don't settle. If there's any, **stop and ask the user** with concrete options and a recommendation. Record the answer in `docs/DECISIONS.md` before coding.
4. **Plan.** Reply with a short plan: files to create or change, tests to write, and how "Done when" will be shown. Wait for approval if the plan touches the API contract, the DB schema, edit ops, prompts or a guard.
5. **Build in small steps.** Write tests first where practical. Run `make lint typecheck test` until green.
6. **Review.** For changes in `tailor/`, `prompts/`, `rules/` or `docmodel/validate.py`, use the `truth-auditor` subagent. For `replica/` or `adapters/`, use `fidelity-reviewer`. Otherwise use `code-reviewer`. Fix what they find.
7. **Close out.**
   - Tick the box in `docs/ROADMAP.md`.
   - Update any spec the work changed.
   - If this completes a milestone, run its gate and record the numbers under the milestone.
   - Report to the user: what was done, how "Done when" was verified, and anything left open.
