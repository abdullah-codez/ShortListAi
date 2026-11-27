# Product

## Problem

People who apply to hundreds of jobs have to re-tailor their resume for each one. Doing it by hand is slow. Existing AI tools are fast, but they fail in two ways: they **destroy the user's format** (everything is poured into one generic template), and they **invent qualifications** to match the job description.

## Promise

For one uploaded resume PDF and one job description, ShortListAI returns three things in about a minute of machine time:

1. A **tailored resume** (PDF + LaTeX) that looks like the uploaded one: same fonts, sizes, margins, heading and entry design, and spacing.
2. **No claim the user can't defend.** Every AI-written statement traces to the uploaded resume, the user's own context text, or an answer the user confirmed.
3. A **gap note** listing what the JD asks for that the user doesn't have, with one practical suggestion per gap.

"Same look" means the same *style system*, not pixel identity. Once bullet text changes length, the page cannot be pixel-identical.

## Users

- **Primary:** students, new grads and early-career engineers applying at volume, many with LaTeX or Overleaf resumes (Jake's template family) and many with Word or Google Docs resumes.
- **Upload format:** PDF only in v1.

## User journey (v1)

1. **Upload a resume PDF.** The system builds a replica. If the replica score is below the threshold, the user sees original and replica side by side and either accepts it or picks a template.
2. **Paste the JD and, optionally, extra context** ("I also built X with Y", metrics, tools).
3. **Answer up to 5 cards.** These are yes/no, a number, or a short phrase. Every card can be skipped, and skipping means the fact is not claimed.
4. **Review the result in the studio.** Each AI change is highlighted and can be accepted or rejected. The user can drag to reorder, click to edit, change fonts and spacing, edit the LaTeX, or switch template.
5. **Download** the PDF, the `.tex`, or an Overleaf-ready zip. The gap note can be downloaded with them.

From the second JD onward, the replica and the saved card answers are reused, so later runs ask fewer questions.

## Scope

**In v1**

- PDF upload
- Replica tiers A (known LaTeX template families, starting with Jake's) and B (generic single-column)
- One JD per run
- Claim map, cards, edit operations, verification, fit check and gap note
- Studio with reorder, click-to-edit, code pane, style panel, template switch and per-change accept/reject
- Accounts, so saved answers persist across runs
- A daily quota

**Not in v1** (do not build without a decision in `DECISIONS.md`)

- `.tex`, `.docx` or Overleaf-project upload
- Batch tailoring of many JDs in one run
- JD scraping from URLs
- Cover letters
- Free positioning of elements on the page (Canva-style)
- Multi-column, graphic or scanned resumes (tier C is detected and routed to the template picker)
- In-browser compilation
- Payments

## Success measures

| Measure | v1 target |
| --- | --- |
| Users who accept the replica without switching template (beta) | ≥ 90% |
| Fabricated claims in the tailoring eval set | 0 |
| Machine time per JD, p50 / p95 | ≤ 60 s / ≤ 120 s |
| Model cost per tailored resume | ≤ $0.06 at DeepSeek peak prices (see `LLM.md`) |
| AI changes accepted without edit (beta) | Tracked; no target until we have a baseline |
