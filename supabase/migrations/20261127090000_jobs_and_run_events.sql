-- Job queue and run events (docs/DATA_MODEL.md → Tables; D-15, D-54).
-- The compile worker (M1-T4) needs these before the rest of the schema lands in M1-T10.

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
create index on run_events (user_id, seq);  -- .claude/rules/database.md: an index starting with user_id

-- Defence in depth (DATA_MODEL.md): RLS on every table. The workers use the service role, which
-- bypasses RLS. Jobs belong to no end user, so they get no policy; events are readable by owner.
alter table jobs enable row level security;
alter table run_events enable row level security;
create policy run_events_owner_read on run_events for select to authenticated
  using (user_id = auth.uid());
