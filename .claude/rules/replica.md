---
paths:
  - "backend/src/shortlist/replica/**"
  - "backend/fonts/**"
---

# Replica engine rules

The spec is `docs/REPLICA_ENGINE.md`.

- **Never drop text.** The coverage gate must hold, so every character of the original lands in a node. If a heuristic can't place a line, the result is `needs_review`, not a guess.
- **Deterministic.** The only exception is `replica_roles` (LLM), which is cached by PDF sha256. Same PDF → same tree and style.
- Thresholds and weights (tiering, role confidence, fingerprint weights) live as named constants with a comment saying where their values came from (corpus run and date). No magic numbers inline.
- **Calibration** only changes spacing, margin and size parameters within StyleSpec bounds, never the content tree, and stays within its compile cap.
- **PDF libraries:** pdfplumber and pypdfium2 only. PyMuPDF is forbidden (AGPL).
- **Fonts:** a new font file needs its licence and sha256 recorded in `fonts.yaml` (OFL/Apache, or the GUST/Bitstream Charter licences per D-51). Mapping rules in `fonts.yaml` must say whether the match is `exact`, `metric` or `closest`. A `closest` substitution must be reported to the user.
- Never read or print files in `corpus/private/`. Use the eval runner, which reports metrics only.
