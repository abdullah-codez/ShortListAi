---
name: contract-change
description: Change a shared contract (API route, request or response shape, DB schema, content-tree/style-spec/edit-op model) spec-first, keeping backend, generated TS types, migrations and docs in sync. Use whenever a change crosses the API, DB or docmodel boundary.
disable-model-invocation: true
argument-hint: "[what changes and why]"
---

# Contract change: $ARGUMENTS

1. **Spec first.** Edit the owning doc and show the user the diff:
   - routes → `docs/API.md`;
   - tables → `docs/DATA_MODEL.md`;
   - tree, style or ops → `docs/DOCUMENT_MODEL.md`.
   If the change touches a product invariant (`CLAUDE.md`), stop and ask the user. If it reverses a decision, add a superseding entry to `docs/DECISIONS.md`.
2. **Models.** Update the Pydantic models, then run `make types` to regenerate `web/src/api/types.gen.ts`.
3. **DB:** add a new migration file. Never edit an old one. Make it backward-compatible where data already exists, and include a data migration for `jsonb` documents if the tree or style shape changed (add a `schema_version` bump and an upgrader in `docmodel/`).
4. **Code:** backend routes and repositories, then web callers. Keep old fields until both sides are migrated.
5. **Tests:** API contract tests for every changed route (auth, 404 for other users, error codes), docmodel validation tests, and migration tests.
6. **Verify:** `make lint typecheck test`. Run evals if the docmodel changed.
