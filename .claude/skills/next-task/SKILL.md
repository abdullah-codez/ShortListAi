---
name: next-task
description: Pick up the next unchecked roadmap task, plan it against the specs, implement it with tests, and tick it off. Use when the user says "next task", "continue the roadmap", or "what should we build next".
disable-model-invocation: true
argument-hint: "[task-id, optional e.g. M1-T3]"
---

# Next roadmap task

1. **Choose the task.** If `$ARGUMENTS` names a task id, use it. Otherwise open `docs/ROADMAP.md` and take the first unchecked task in the earliest milestone whose gate isn't recorded as passed. Never skip ahead to a later milestone.
2. **Load context.** Read `REVISED.md`, then only the relevant section of the one spec the task references, and grep `docs/DECISIONS.md` for the D-ids you need (don't read it or `docs/` in full). Read only the code you need.
3. **Check for gaps.** For every choice the specs and decisions don't settle, follow REVISED.md §10: pick the simplest sensible default, log it as a one-to-three-line entry in `docs/DECISIONS.md`, and continue. Stop and ask only for: anything touching REVISED.md §1, an irreversible DB schema choice, anything that costs money, or deleting user data.
4. **Plan.** Keep it to a few lines: files to create or change, tests to write, and how "Done when" will be shown. Don't wait for approval unless step 3 says to ask.
5. **Build in small steps.** Write tests first where practical. Run `make lint typecheck test` until green.
6. **Review** (REVISED.md §10). At most one reviewer pass per PR, and only when the change touches REVISED.md §1 (`truth-auditor` for tailoring, prompts and edit ops). `fidelity-reviewer` runs once at the end of M2; `code-reviewer` is optional. At most one fix round, and only for real bugs a normal user would plausibly hit. Exotic edge cases go in `docs/KNOWN_LIMITS.md` as one line each.
7. **Close out.**
   - Tick the box in `docs/ROADMAP.md`.
   - Update any spec the work changed.
   - If this completes a milestone, run its gate and record the numbers under the milestone.
   - Report to the user: what was done, how "Done when" was verified, and anything left open.
