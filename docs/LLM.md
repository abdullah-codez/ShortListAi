Partly superseded by REVISED.md.

# LLM usage

All model calls go through **`ModelPort`** (`backend/src/shortlist/llm/port.py`). No other module imports a provider SDK. Code asks for a **role**, never a vendor model name.

## Roles and routing

| Role | Used by | Default model (env) |
| --- | --- | --- |
| `extract` | `extract_facts`, `analyze_jd`, `replica_roles` (with image) | `MODEL_EXTRACT=deepseek-flash` |
| `verify` | `verify_support` | `MODEL_VERIFY=deepseek-flash` |
| `plan` | `claim_map`, `card_wording`, `role_match` | `MODEL_PLAN=deepseek-v4-pro` |
| `write` | `tailor_edits`, `tailor_fix`, `tailor_tighten` | `MODEL_WRITE=deepseek-v4-pro` |
| `audit` | sampled cross-family audit (CI + 10% of runs) | `AUDIT_PROVIDER` (open decision O-03) |

Model IDs as of 2026-11-27 (re-checked 2026-12-04, D-65) come from DeepSeek's pricing page (https://api-docs.deepseek.com/quick_start/pricing). `deepseek-flash` serves DeepSeek-V4.1-Flash-1017 and accepts image input. `deepseek-v4-pro` serves DeepSeek-V4-Pro-0813 and does **not** accept images. `deepseek-v4-flash` is a retired alias. **Re-verify these before changing them.** Don't trust memory.

## ModelPort

```python
class ModelPort(Protocol):
    async def structured(self, role: Role, prompt: PromptRef, inputs: dict, schema: type[T], *,
                         images: list[bytes] = [], run: RunCtx) -> T: ...
```

**Behaviour**

1. Load the prompt file, render the inputs, and put the static parts **first**: system rules, rulebook, then the candidate's facts. Variable parts (JD, task) go last, so provider prefix caching hits.
2. Choose the output strategy from the model's **capability profile** (`llm/profiles.py`):
   - native JSON-schema output if supported;
   - else strict tool calling (DeepSeek strict mode on the beta base URL), if `profiles.strict_tools`;
   - else JSON mode.
   All three are validated with Pydantic.
3. **Validation failure:** one repair retry that sends back the validation error. If it fails again, raise `InvalidOutput`.
4. **Transport errors** (timeout, 429, 5xx): retry 2 times with jittered backoff (1 s, 4 s). Then use the fallback provider if one is configured. Otherwise raise `ModelUnavailable`.
5. **Thinking mode** is off unless `LLM_THINKING=true` or the prompt's front matter sets `thinking: true`. It can only be enabled after an eval shows a gain.
6. **Record every call** in `llm_calls` (metadata only) and as a trace span. Add the cost to the run.
7. **Budget:** abort with `BudgetExceeded` if the run would exceed its limits (below).

There is no regex fallback output. The caller decides the failure behaviour (`TAILORING_PIPELINE.md` → Failure policy).

## Prompts

Each prompt is a file at `backend/prompts/<name>.v<N>.md` with front matter:

```markdown
---
name: claim_map
version: 3
role: plan
schema: ClaimMapOutput          # Pydantic model; its JSON schema is inlined into the request
inputs: [requirements, facts, saved_answers]
thinking: false
max_output_tokens: 4000
---
<system and task text; includes the hard rules from TAILORING_PIPELINE.md verbatim>
```

- `llm/prompts.py` loads the **highest version unless it's pinned** in `llm/pins.yaml`. A change always creates a new version file; the old one stays.
- Prompt changes go through `/prompt-change`, which runs `make eval-tailor` against the baseline.
- Prompt inputs are rendered as compact, labelled blocks (`[f_12] …`, `[q_3] must · …`). Don't send full JSON blobs when a list will do.

Prompts in v1: `extract_facts`, `analyze_jd`, `replica_roles`, `claim_map`, `card_wording`, `role_match`, `tailor_edits`, `tailor_fix`, `tailor_tighten`, `verify_support`.

## Prices and cost accounting

Prices live in `backend/src/shortlist/llm/prices.yaml`, with `source_url` and `checked_on`. Never hard-code them.

```yaml
checked_on: 2026-11-27
source_url: https://api-docs.deepseek.com/quick_start/pricing
peak_hours_utc: ["01:00-04:00", "06:00-10:00"]   # Mon-Fri; off-peak = half price
models:
  deepseek-flash:  {in_hit: 0.006, in_miss: 0.30, out: 1.20}    # USD per 1M tokens, peak
  deepseek-v4-pro: {in_hit: 0.044, in_miss: 1.32, out: 3.96}
```

These are estimates per resume, at peak, before caching. Replace them with measured numbers after M3.

| Call | Role | Tokens in / out | USD |
| --- | --- | --- | --- |
| `extract_facts` (once per resume) | extract | 5k / 3k | 0.0051 |
| `replica_roles` (only when needed) | extract | 4k / 1.5k | 0.0030 |
| `analyze_jd` | extract | 3k / 1.2k | 0.0023 |
| `extract_facts` on context text | extract | 2k / 1k | 0.0018 |
| `claim_map` | plan | 7k / 3k | 0.0211 |
| `card_wording` (only with a metric or ownership card) | plan | 0.6k / 0.3k | ≈ 0.002 |
| `tailor_edits` | write | 8k / 3k | 0.0224 |
| `verify_support` | verify | 6k / 1.5k | 0.0036 |
| `tailor_fix` + `tailor_tighten` (average) | write | 2k / 0.7k | 0.0054 |
| **Per tailor run** | | | **≈ 0.057** |

## Budgets (per run, in `llm/budget.py`)

| Limit | Ingest | Tailor |
| --- | --- | --- |
| LLM calls | 4 | 10 |
| Output tokens | 12k | 20k |
| Cost (USD) | 0.03 | 0.15 |
| Wall time | 60 s | 180 s (excluding card wait) |

## Tracing and privacy

- Spans are sent with OpenTelemetry to Langfuse: run → node → LLM call, with token counts and cost.
- Prompt and response bodies contain resume text, which is personal data. Send them to Langfuse **only** when decision O-07 allows it. Until then, log metadata only.

## Model qualification

Before changing any `MODEL_*` value or adding a provider:

1. Run `make eval-tailor` on the held-out set with the candidate model.
2. It must match or beat the incumbent on fabrication (0), coverage and writing-rule errors, and stay within the cost and latency targets.
3. Record the result in `DECISIONS.md`.
