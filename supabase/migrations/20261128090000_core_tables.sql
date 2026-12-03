-- The rest of the schema (docs/DATA_MODEL.md → Tables; M1-T10, D-61).
-- RLS is on everywhere (defence in depth). The API and workers use the service role and filter
-- by user_id themselves (SECURITY.md → Access control); the policies cover direct access with
-- an end-user token.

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
  score jsonb,
  fonts_substituted jsonb not null default '[]',
  page_count int,
  base_document_id uuid,
  error jsonb,
  created_at timestamptz not null default now()
);
create index on resumes (user_id, created_at desc);

create table documents (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users on delete cascade,
  resume_id uuid not null references resumes on delete cascade,
  kind text not null check (kind in ('base','tailored')),
  run_id uuid,
  current_version int not null default 0,
  created_at timestamptz not null default now()
);
create index on documents (user_id, created_at desc);
alter table resumes add foreign key (base_document_id) references documents on delete set null;

create table document_versions (
  document_id uuid not null references documents on delete cascade,
  version int not null,
  parent_version int,
  created_by text not null check (created_by in ('ingest','tailor','studio')),
  tree jsonb not null,
  style jsonb not null,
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
  id text not null,
  user_id uuid not null,
  run_id uuid,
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
create index on facts (user_id, resume_id);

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
  key text not null,
  question text not null,
  value jsonb,
  run_id uuid,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, key)
);

create table usage_daily (
  user_id uuid not null,
  day date not null,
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

alter table profiles enable row level security;
alter table resumes enable row level security;
alter table documents enable row level security;
alter table document_versions enable row level security;
alter table facts enable row level security;
alter table tailor_runs enable row level security;
alter table saved_answers enable row level security;
alter table usage_daily enable row level security;
alter table llm_calls enable row level security;  -- no user data; service role only

create policy profiles_owner on profiles for all to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());
create policy resumes_owner on resumes for all to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());
create policy documents_owner on documents for all to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());
create policy document_versions_owner on document_versions for all to authenticated
  using (exists (select 1 from documents d where d.id = document_id and d.user_id = auth.uid()))
  with check (exists (select 1 from documents d where d.id = document_id and d.user_id = auth.uid()));
create policy facts_owner on facts for all to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());
create policy tailor_runs_owner on tailor_runs for all to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());
create policy saved_answers_owner on saved_answers for all to authenticated
  using (user_id = auth.uid()) with check (user_id = auth.uid());
create policy usage_daily_owner_read on usage_daily for select to authenticated
  using (user_id = auth.uid());
