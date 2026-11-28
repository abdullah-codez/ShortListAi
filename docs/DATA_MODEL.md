# Data model

The data lives in Postgres (Supabase) and Supabase Storage. Migrations are plain SQL in `supabase/migrations/<YYYYMMDDHHMMSS>_<name>.sql`, applied by `make db-migrate`. Never edit a migration that has already been applied; add a new one.

`make db-migrate` (`shortlist.store.migrate`) applies pending files in version order, each in its own transaction, under an advisory lock. It records them in `shortlist_meta.schema_migrations (version, name, checksum, applied_at)`. That schema is separate so it's never exposed through Supabase's `public` API. The migrator refuses to run, applying nothing, if an applied file's SHA-256 changed, an applied file is missing, or a pending file is older than the newest applied one. It also refuses if another run holds the lock.

- **No `begin;`/`commit;` in a migration file.** The migrator wraps each file in its own transaction, and a file that ends it early breaks that guarantee. Statements that can't run inside a transaction (e.g. `create index concurrently`) need their own migration design; ask first.
- **Connection:** run `db-migrate` against Supabase over the direct or session-mode connection, never the transaction pooler (port 6543), or the session advisory lock means nothing.

Locally and in CI, `auth.users`, `auth.uid()` and the Supabase roles come from the dev-only shim `infra/postgres/init/00_supabase_auth_shim.sql` (D-35). Supabase provides the real ones in production.

The API and workers connect with the service role. **Every repository query filters by `user_id`.** That is the primary access control. RLS is enabled on every table as defence in depth (policies: owner = `auth.uid()`).

## Tables

```sql
-- app profile; identities live in auth.users (Supabase Auth)
create table profiles (
  user_id uuid primary key references auth.users on delete cascade,
  daily_quota_override int,
  created_at timestamptz not null default now()
);

create table resumes (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users on delete cascade,
  filename text not null,
  sha256 text not null,
  storage_path text not null,
  status text not null check (status in ('ingesting','ready','needs_review','unsupported','failed')),
  tier text check (tier in ('A','B','C')),
  adapter text,
  score jsonb,                    -- ReplicaScore
  fonts_substituted jsonb not null default '[]',
  page_count int,
  base_document_id uuid,          -- fk added after documents
  error jsonb,
  created_at timestamptz not null default now()
);
create index on resumes (user_id, created_at desc);

create table documents (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users on delete cascade,
  resume_id uuid not null references resumes on delete cascade,
  kind text not null check (kind in ('base','tailored')),
  run_id uuid,                    -- tailored only
  current_version int not null default 0,
  created_at timestamptz not null default now()
);
alter table resumes add foreign key (base_document_id) references documents on delete set null;

create table document_versions (
  document_id uuid not null references documents on delete cascade,
  version int not null,
  parent_version int,
  created_by text not null check (created_by in ('ingest','tailor','studio')),
  tree jsonb not null,            -- ContentTree
  style jsonb not null,           -- StyleSpec
  changes jsonb not null default '[]',
  pdf_path text, tex_path text,
  layout_map jsonb, tex_line_map jsonb,
  page_count int,
  compile_status text not null default 'pending' check (compile_status in ('pending','ok','failed')),
  compile_error text,
  created_at timestamptz not null default now(),
  primary key (document_id, version)
);

create table facts (
  resume_id uuid not null references resumes on delete cascade,
  id text not null,               -- "f_12"; unique per resume
  user_id uuid not null,
  run_id uuid,                    -- set for source='context'
  source text not null check (source in ('resume','context','answer')),
  kind text not null,
  text text not null,
  node_id text, span_start int, span_end int,
  answer_id uuid,
  skills text[] not null default '{}',
  numbers text[] not null default '{}',
  period text,
  primary key (resume_id, id)
);

create table tailor_runs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users on delete cascade,
  resume_id uuid not null references resumes on delete cascade,
  document_id uuid references documents on delete set null,
  status text not null check (status in ('queued','running','awaiting_cards','done','failed')),
  stage text,
  jd_text text not null,
  context_text text,
  requirements jsonb, claim_map jsonb, cards jsonb, answers jsonb,
  coverage jsonb, gap_note jsonb,
  error jsonb,
  cost_usd numeric(10,5) not null default 0,
  created_at timestamptz not null default now(),
  finished_at timestamptz
);
create index on tailor_runs (user_id, created_at desc);

create table saved_answers (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users on delete cascade,
  key text not null,              -- skill:<canon> | metric:<resume>:<node> | own:<resume>:<node>
  question text not null,
  value jsonb,                    -- null = answered "no"
  run_id uuid,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, key)
);

create table jobs (
  id bigserial primary key,
  kind text not null check (kind in ('ingest','tailor','compile','resume_cards')),
  payload jsonb not null,
  status text not null default 'queued' check (status in ('queued','running','done','failed')),
  attempts int not null default 0,
  max_attempts int not null default 3,
  run_after timestamptz not null default now(),
  locked_by text, locked_at timestamptz,
  last_error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index on jobs (kind, status, run_after);

create table run_events (
  seq bigserial primary key,
  user_id uuid not null,
  run_id uuid, document_id uuid,
  type text not null,             -- stage | cards | compiled | failed | done
  payload jsonb not null,
  created_at timestamptz not null default now()
);
create index on run_events (run_id, seq);
create index on run_events (document_id, seq);
create index on run_events (user_id, seq);

create table usage_daily (
  user_id uuid not null,
  day date not null,              -- UTC
  tailor_runs int not null default 0,
  primary key (user_id, day)
);

create table llm_calls (          -- metadata only, never prompt or response text
  id bigserial primary key,
  run_id uuid, resume_id uuid,
  role text not null, model text not null,
  prompt_name text not null, prompt_version int not null,
  tokens_in int, tokens_cached int, tokens_out int,
  cost_usd numeric(10,6), latency_ms int,
  ok boolean not null, error_code text,
  created_at timestamptz not null default now()
);
```

The LangGraph checkpoint tables are created by `langgraph-checkpoint-postgres` `setup()` in a separate schema, `langgraph`. Don't hand-write them.

## Quota

`POST /tailor-runs` increments `usage_daily` in the same transaction that inserts the run:

```sql
insert … on conflict (user_id, day) do update set tailor_runs = usage_daily.tailor_runs + 1 where usage_daily.tailor_runs < $limit
```

Zero rows updated → `429 quota_exceeded`. A run that fails decrements the count again. Ingest isn't counted against the quota, but it is rate-limited (`SECURITY.md`).

## Storage

Both buckets are private. Access is through signed URLs only (10 min). In development, `STORAGE_BACKEND=local` keeps the same paths under `STORAGE_LOCAL_DIR` and signs links with an HMAC (D-61).

| Bucket | Path | Content |
| --- | --- | --- |
| `uploads` | `{user_id}/{resume_id}/original.pdf` | The uploaded file |
| `uploads` | `{user_id}/{resume_id}/pages/{n}.png` | Original page images (review and scoring) |
| `outputs` | `{user_id}/{document_id}/v{version}/resume.pdf` · `resume.tex` · `resume.synctex.gz` · `page-{n}.png` · `layout.json` | Compile outputs (D-54) |

## Retention and deletion

- `DELETE /resumes/{id}` removes the storage objects, then the row. The cascade removes documents, versions, facts and runs.
- Deleting an account removes everything, including saved answers.
- A finished `compile` job drops `payload.tex` (D-54). `jobs` and `run_events` older than 30 days are purged daily. `llm_calls` is kept for 90 days and holds no content.
