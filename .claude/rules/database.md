---
paths:
  - "supabase/migrations/**"
  - "backend/src/shortlist/store/**"
---

# Database rules

The schema is in `docs/DATA_MODEL.md`. Update it in the same change as any migration.

- **Migrations are append-only.** Never edit an applied migration; add `supabase/migrations/<YYYYMMDDHHMMSS>_<name>.sql`.
- Every new table with user data has a `user_id` column, an index starting with it, RLS enabled, and an owner policy.
- `jsonb` columns that hold Pydantic models are validated by that model when read. Never trust raw JSON.
- No prompt or response text in any table (`llm_calls` is metadata only).
- The quota update stays atomic (one conditional upsert). Never use read-then-write.
- Deleting a resume or account must remove storage objects too. Keep the delete-everything integration test green.
