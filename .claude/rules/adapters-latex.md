---
paths:
  - "backend/src/shortlist/adapters/**"
  - "backend/src/shortlist/compile/**"
  - "backend/**/*.tex.j2"
  - "backend/**/*.cls"
---

# Adapter and LaTeX rules

The full contract is in `docs/DOCUMENT_MODEL.md` → Adapters. Key points:

- **Markers are mandatory.** Bullets, paragraphs, skills rows and contacts each go on one line ending in `%@n:<id>`. Entries and sections are wrapped in `%@begin:<id>` / `%@end:<id>`. The layout map and the code-pane parser depend on this.
- **Escape everything.** User and AI text goes through `escape_latex()`, and URLs through `href_target()` / `href_display()`. Never use `|safe` on content. Jinja uses custom delimiters (`<< >>`, `<% %>`), so don't switch back to `{{ }}`.
- **Determinism:** the same input gives the same bytes. No dates, no random ids, no dict-order dependence.
- Every `StyleSpec` field the adapter claims to support must change the output. Add a test per field.
- Fonts load only through `fontspec` with paths from `backend/fonts/fonts.yaml`. Never rely on system fonts.
- **Forbidden in templates and in any generated LaTeX:** `\write18`, `\immediate\write`, `\openin`, `\openout`, `\input`/`\include` of anything other than adapter-owned files, `\catcode` changes on user content.
- Compile with `tectonic --untrusted --synctex`. Never add `-Z shell-escape`.
- **Golden files** (`backend/tests/golden/<adapter>/`) change only with `--update-golden`, and the diff must be explained in the PR.
- After changing an adapter, run `make eval-replica` and get a review from the `fidelity-reviewer` subagent.
