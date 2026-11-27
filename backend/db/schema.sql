-- ShortListAI persistence schema for hosted Supabase.
-- Run once: Supabase dashboard -> SQL Editor -> New query -> paste -> Run.
-- Safe to re-run (everything is "if not exists").
--
-- The backend connects with the service-role (secret) key, which bypasses
-- Row Level Security. RLS is enabled with NO policies, so the public anon /
-- publishable key cannot read or write any of these tables.

-- Anonymous beta sessions and the daily generation quota.
create table if not exists public.beta_sessions (
    session_token    text primary key,
    generation_count integer     not null default 0,
    created_at       timestamptz not null default now(),
    last_used_at     timestamptz not null default now()
);

-- One row per resume generation. Columns mirror backend/schemas/job.py
-- (ResumeJob) exactly: the backend upserts job.model_dump(), so a new field
-- on ResumeJob needs a matching column here.
create table if not exists public.resume_jobs (
    id                   uuid primary key,
    session_token        text,
    status               text        not null default 'pending',
    stretch_level        text        not null default 'moderate',
    jd_text              text        not null default '',
    candidate_context    text        not null default '',
    original_resume_ast  jsonb,
    jd_analysis          jsonb,
    final_resume_ast     jsonb,
    lint_report          jsonb,
    output_pdf_path      text,
    output_tex_path      text,
    page_count           integer     not null default 1,
    interview_warnings   jsonb       not null default '[]'::jsonb,
    metric_placeholders  jsonb       not null default '[]'::jsonb,
    error_message        text,
    created_at           timestamptz not null default now(),
    updated_at           timestamptz not null default now()
);

create index if not exists resume_jobs_session_token_idx on public.resume_jobs (session_token);

-- Beta feedback (unlocks the editor in the UI).
create table if not exists public.feedback_submissions (
    id             bigint generated always as identity primary key,
    session_token  text        not null,
    feedback_text  text        not null,
    rating         smallint    not null default 5 check (rating between 1 and 5),
    email          text,
    submitted_at   timestamptz not null default now()
);

-- Atomic quota change (+1 when a generation starts, -1 refund on failure).
-- A single UPDATE, so concurrent requests from one session cannot both read
-- the same count and overwrite each other. Returns the new count.
create or replace function public.adjust_generation_count(p_session_token text, p_delta integer)
returns integer
language sql
security definer
set search_path = public
as $$
    update public.beta_sessions
       set generation_count = greatest(0, generation_count + p_delta),
           last_used_at     = case when p_delta > 0 then now() else last_used_at end
     where session_token = p_session_token
    returning generation_count;
$$;

revoke execute on function public.adjust_generation_count(text, integer) from public, anon, authenticated;
grant  execute on function public.adjust_generation_count(text, integer) to service_role;

alter table public.beta_sessions        enable row level security;
alter table public.resume_jobs          enable row level security;
alter table public.feedback_submissions enable row level security;
