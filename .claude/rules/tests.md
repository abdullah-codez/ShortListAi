---
paths:
  - "backend/tests/**"
  - "backend/evals/**"
  - "web/**/*.test.ts"
  - "web/**/*.test.tsx"
  - "corpus/**"
---

# Test and eval rules

See `docs/TESTING.md`.

- Tests never call real model APIs (use `FakeModelPort`), never read `corpus/private/`, and never need network access except to the Postgres service in integration tests.
- Fixtures use synthetic people and companies only. Never copy text from a real resume into a fixture.
- Every guard and rule ID has at least one passing case and one failing case.
- **Never edit a baseline** in `backend/evals/baselines/` to make a run pass. Baselines change only with `--update-baseline` in a reviewed change that shows before/after.
- Never relabel a corpus item, case or golden file to match current output without explaining why the old label was wrong.
- Eval runners print metrics and item ids only, never document text.
