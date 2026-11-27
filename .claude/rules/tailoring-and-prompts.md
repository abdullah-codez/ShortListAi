---
paths:
  - "backend/src/shortlist/tailor/**"
  - "backend/src/shortlist/llm/**"
  - "backend/src/shortlist/rules/**"
  - "backend/src/shortlist/docmodel/validate.py"
  - "backend/prompts/**"
---

# Tailoring, LLM and prompt rules

The specs are `docs/TAILORING_PIPELINE.md` and `docs/LLM.md`. These rules protect the trust promise.

- **No claim without a cited fact.** Every op that writes text must carry `cites`, and verification must check them. Don't add any code path that writes page text outside an `EditOp`.
- **Never weaken a guard to make a test or an eval pass.** That covers anchoring, `guard_claims`, `validate.py`, the verification checks and the equivalence table. If a guard seems wrong, stop and explain why to the user.
- Never add an op type that can write a locked field or delete a node.
- Additions to `EQUIVALENTS` must go **specific → general**, need a one-line justification in the same change, and need a review by the `truth-auditor` subagent.
- **Model access** goes only through `ModelPort` with a role. Never import `openai` or any provider SDK outside `llm/`. Never hard-code a model id or price. They come from config and `llm/prices.yaml`.
- **Prompts** are files in `backend/prompts/`. A change creates a new version file (`<name>.v<N+1>.md`), and the old version stays. Each prompt contains the four hard rules from `docs/TAILORING_PIPELINE.md` → Prompt contracts, word for word. Use `/prompt-change`.
- Prompts never contain real resume text. Examples in prompts are synthetic.
- Tests use `FakeModelPort` with scripted outputs. Never call a real model in unit or integration tests.
- A change that affects output runs `make eval-tailor` and must not regress `fabrications`, `trap_hits`, `locked_drift` or `rule_errors` (all must stay 0).
