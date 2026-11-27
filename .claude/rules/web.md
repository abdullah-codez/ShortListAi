---
paths:
  - "web/**"
---

# Web rules

The spec is `docs/STUDIO.md`; the API contract is `docs/API.md`.

- TypeScript strict. Types for API data come from `web/src/api/types.gen.ts` (`make types`). Never hand-write or edit API types.
- All HTTP goes through `web/src/api/client.ts`. It throws a typed `ApiError` with `code`, so branch on `code`, never on message text (v1 bug U1).
- **Server state** lives in TanStack Query, keyed by document id + version. **UI state** lives in Zustand. Never mutate objects held in state; use immutable updates (v1 bug U11).
- **Stale guard:** any response or WebSocket event carrying a document `version` lower than the one displayed is ignored. Test this.
- Studio mutations go through the ordered mutation queue. Never send them in parallel.
- Drag-and-drop uses `@dnd-kit` with the keyboard sensor enabled. Drop constraints follow the table in `docs/STUDIO.md`.
- No fake progress. Progress comes only from server events.
- **Don't add UI that invents content.** Placeholder text for new items must be obviously generic ("Describe an accomplishment"), never plausible claims (v1 bug U12).
- Use Vitest for logic (overlay scaling, stale guard, queue, drop rules).
