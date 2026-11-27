---
name: new-adapter
description: Add a Tier A template adapter for a resume LaTeX template family (render, parse, fingerprint, extract, tests, synthetic corpus). Use when adding support for a new template such as Deedy, AltaCV, Awesome-CV, moderncv or RenderCV.
disable-model-invocation: true
argument-hint: "[adapter-id] [reference .tex path or template URL]"
---

# Add a Tier A adapter: $0

Contract: `docs/DOCUMENT_MODEL.md` → Adapters. Tiering and extraction: `docs/REPLICA_ENGINE.md`.

1. **Reference source.** You need the template's original `.tex` (the path or URL in `$1`). If it's missing, ask the user. Never reconstruct a template from memory. Check its licence allows reuse, and record the licence in `adapters/$0/LICENSE.md`.
2. **Scope check.** Confirm it is single-column, or two-column in a way the tiering rules already accept. If it's multi-column, stop: that's tier C, and supporting it needs a decision in `DECISIONS.md`.
3. **Map to the model.** Write `adapters/$0/MAPPING.md`: each template macro → node kind and fields; each visual parameter → a `StyleSpec` field or an `adapter_params` field (with a Pydantic model and bounds).
4. **Render** `adapters/$0/template.tex.j2` with markers, escaping, `fontspec` fonts and deterministic output. Add golden tests.
5. **Parse:** a grammar for the template's macros, a raw-node fallback, and parse-error rejection. Add the stability test.
6. **Fingerprint + extract** from a `PageModel`. Add `evals/synth.py` support for `$0`. Then show:
   - tree and style recovery on 50 synthetic docs;
   - `fingerprint ≥ 0.8` on its own docs and `< 0.5` on every other adapter's docs.
7. **Register** in `adapters/registry.py`, and add thumbnails for the template picker.
8. **Measure:** run `make eval-replica`. There must be no regression on other adapters. Get a review from the `fidelity-reviewer` subagent.
9. **Record** the adapter in `docs/REPLICA_ENGINE.md` (fingerprint features) and in `docs/DECISIONS.md`.
