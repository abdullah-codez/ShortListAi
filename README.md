# ShortListAI

> **This is v2, a ground-up rebuild in progress.** Nothing from v1's code runs here.
> **v1** (the 4-agent pipeline) is frozen at tag [`v1-final`](../../tree/v1-final), also on branch [`v1`](../../tree/v1). Commits below "v2 rebuild starts here" in this branch's history are v1.

Upload your resume PDF and paste a job description. ShortListAI returns a tailored resume that looks like the one you uploaded and claims nothing you haven't backed up. Anything it is unsure about, it asks you through quick, skippable questions. It also gives you a short note on what the job asks for that you don't have yet.

- **Your format, kept.** The PDF is rebuilt as an editable LaTeX replica of your own layout. If your layout can't be replicated faithfully (multi-column or designed resumes), you choose a template instead.
- **Trustworthy.** Every changed bullet cites the facts it came from. Names, titles, companies and dates are never touched.
- **Fast.** About a minute of machine time per job description.
- **Editable.** Drag sections, entries and bullets on the preview, click any text to edit it, change fonts and spacing, or edit the LaTeX directly.

## Status

v2 is a rebuild. See `docs/ROADMAP.md` for the current milestone. What was carried over from v1, and what wasn't, is in `docs/MIGRATION_FROM_V1.md`.

## Quick start

Requirements: Python 3.12, `uv`, Node 20+, npm, Docker (for Postgres and the compile worker), Tectonic.

```bash
cp .env.example .env      # fill in keys
make setup
make api        # http://localhost:8000
make worker
make compiler
make web        # http://localhost:5173
```

## Documentation

Start with `CLAUDE.md` (the project index), then `docs/PRODUCT.md` and `docs/ARCHITECTURE.md`.

## Licence

To be decided (see `docs/DECISIONS.md`, O-08). Dependencies are restricted to permissive licences.
