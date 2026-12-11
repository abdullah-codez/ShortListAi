Partly superseded by REVISED.md.

# Security and privacy

Resumes are personal data. The compiler runs user-editable LaTeX. Those two facts drive every rule here.

## Uploads

- **PDF only.** Check the magic bytes (`%PDF-`), not just the extension or content type. Reject encrypted PDFs.
- **Size:** read with a hard limit of `UPLOAD_MAX_MB` (default 5 MB). Reject at the limit; never buffer an unbounded body.
- **Pages:** more than 2 → tier C. More than 10 → reject.
- **Text inputs:** reject JD longer than `JD_MAX_CHARS` and context longer than `CONTEXT_MAX_CHARS`.
- **Rate limits:** uploads 10/hour per user; tailor runs per the daily quota (`DATA_MODEL.md`); studio mutations 120/minute per user.
- **All validation happens before quota is charged** (v1 bug S4).

## Compile sandbox

The compile worker is the only process that runs Tectonic on user-influenced input. (The exceptions run only our own documents: `make setup`'s warm-up, `shortlist.compile.warmup`, and the image build's `shortlist.bake`. The job worker also compiles adapter output to check a replica and count pages; it runs Tectonic the same way and is hardened the same way.)

- Its own container (`infra/compiler.Dockerfile`, the `compiler` service in `infra/docker-compose.yml`, D-84), as a non-root user (uid 10001), with a read-only root filesystem, no capabilities and `no-new-privileges`. Writable: only a small `noexec` tmpfs at `/tmp` for the job's temp directory. No secrets are baked into the image; the worker gets them from its environment and marks itself non-dumpable, so Tectonic (same user) can't read them from `/proc` (`compile/sandbox.py`). CI checks all of this inside the built image (`python -m shortlist.compile.sandbox`).
- No shell escape. Always invoke Tectonic with `--untrusted`, its documented mode for untrusted input, which keeps shell escape disabled even if requested. Also set `TECTONIC_UNTRUSTED_MODE=1` in the container. Never pass `-Z shell-escape`. User-supplied LaTeX (`raw` nodes and `raw_preamble`) may use only an allow-list of formatting commands, environments and packages, checked when the tree or style is validated (D-55). Before every compile the worker also scans the whole document for `\write18`, `\input`, `\include`, `\openin`/`\openout`, name-building and catcode tricks, forbidden environments and unlisted packages (D-54). `--untrusted` does not confine file access, so the container's confinement below is required in production (M5-T1).
- The bundle is baked into the image (`shortlist.bake`) and the worker compiles with `--only-cached`, so a compile never uses the network. The container's network is only for Postgres and Storage.
- Limits: `COMPILE_TIMEOUT_S` (20 s) wall time, per-process rlimits (D-54), container CPU, memory and pid limits, one compile per process, and `COMPILE_MAX_CONCURRENCY=1` per container (so no job's temp files sit beside another's).
- Outputs larger than 10 MB, or more than 4 pages, are treated as a failed compile.
- Generated text is always escaped by adapters (`DOCUMENT_MODEL.md` → Rendering contract).

## Access control

- Supabase JWT on every route except health. `user_id` comes from the token, never from the request body.
- Repositories filter every query by `user_id`. Another user's id returns 404.
- Storage is private. Signed URLs expire in 10 minutes. Storage paths are never accepted from the client.
- CORS uses an explicit allow-list (`CORS_ORIGINS`), never `*` with credentials (v1 bug H3).
- Ids in paths are validated as UUIDs before any storage path is built.

## Secrets

- Secrets live in `.env` locally and in the host's secret store in production. `.env` is gitignored, and Claude Code is denied read access to it (`.claude/settings.json`).
- No secrets in logs, traces, errors or `/health`.

## Personal data

| Data | Where | Retention |
| --- | --- | --- |
| Uploaded PDF, page images | Storage `uploads` | Until the user deletes the resume or the account |
| Content trees, facts, runs, answers | Postgres | Same |
| Prompt and response bodies | **Not stored** by us. Sent to Langfuse only if O-07 allows | — |
| `llm_calls` metadata | Postgres | 90 days |
| Application logs | Host | 14 days, with request bodies redacted |

- **The model provider sees resume and JD text.** Say so in the privacy notice. Decision O-07 covers the provider and data-retention terms.
- **Eval corpus:** real resumes need written consent. They're stored in `corpus/private/` (gitignored) and in a private bucket for CI. They never appear in committed code, tests, fixtures, logs or commit messages. Claude Code has no Read permission on `corpus/private/`; eval scripts read it and output metrics only.
- **Delete endpoints** for resumes, answers and accounts must remove storage objects as well as rows. This is tested.

## Dependencies

- Permissive licences only (MIT, BSD, Apache-2.0, ISC; for fonts, OFL plus the GUST and Bitstream Charter licences, D-51). No AGPL or GPL runtime dependencies.
- Pin versions with lockfiles (`uv.lock`, `package-lock.json`). Dependabot or Renovate runs weekly.
