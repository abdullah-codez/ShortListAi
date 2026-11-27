# Glossary

| Term | Meaning |
| --- | --- |
| **Adapter** | Code that renders a content tree + style spec into LaTeX for one template family, and parses that LaTeX back. `adapters/<id>/` |
| **Base document** | The resume's master document lineage. Version 0 is the replica. Tailor runs fork from its current version |
| **Card** | A skippable question shown during a tailor run (yes/no, number, short text). A skip means don't claim |
| **Change** | The record of one applied edit op on a tailored version, with before/after, cites, reason and status (pending, accepted, rejected) |
| **Claim map** | Each JD requirement marked `met`, `confirm` or `gap`, with supporting fact ids |
| **Content tree** | What the resume says: header, sections, entries, bullets, skills rows, raw nodes, with stable ids |
| **Coverage** | Met must-haves and nice-to-haves over their totals, shown in place of an "ATS score" |
| **Edit op** | A tailoring change (`rewrite_bullet`, `add_bullet`, `move`, `hide`, `rewrite_skills_row`, `rewrite_tech`, `rewrite_summary`, `suggest`) |
| **Equivalence table** | `rules/canon.py:EQUIVALENTS`: the only specific→general skill mappings tailoring may use |
| **Fact** | An atomic, anchored piece of evidence about the candidate, from the resume, the context text or a card answer |
| **Fit** | Checking that a tailored version keeps the base page count and has no orphan lines, and fixing it if not |
| **Gap note** | The list of requirements the candidate lacks, plus skipped cards, each with a suggestion. Never on the page |
| **Layout map** | Node id → boxes on PDF pages, produced by each compile. It drives the studio overlay |
| **Locked field** | A field tailoring can't write: names, titles, companies, dates, degrees, institutions, contacts, section titles |
| **Marker** | `%@n:<id>` / `%@begin:<id>` / `%@end:<id>` comments in generated LaTeX that tie lines to nodes |
| **ModelPort** | The only interface to LLMs. Callers request a role, not a model |
| **PageModel** | The parsed PDF: chars, lines, spans, graphics, links, metadata |
| **Pinned** | A node the user protected from tailoring |
| **Raw node** | A node holding user-written LaTeX the adapter can't parse. It moves as a unit and tailoring never edits it |
| **Replica** | The base document v0 rebuilt from the uploaded PDF |
| **Replica score** | Line-alignment and SSIM comparison of the replica with the original |
| **Saved answer** | A card answer persisted per user under a reuse key |
| **Style spec** | How the resume looks: page, fonts, header, headings, entry rows, bullets, skills, links, spacing |
| **Tier** | Replica class: A (known template family), B (generic single-column), C (unsupported) |
| **Version** | An immutable snapshot of a document: tree + style + changes + compile outputs |
