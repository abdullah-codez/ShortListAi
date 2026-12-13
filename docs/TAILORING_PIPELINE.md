Partly superseded by REVISED.md.

# Tailoring pipeline

There are two LangGraph graphs, both run by the job worker and both checkpointed in Postgres (`thread_id = run_id`):

- **Ingest:** once per upload. It runs the replica engine (`REPLICA_ENGINE.md`), then extracts **facts**.
- **Tailor:** once per JD. It produces a new document version, a change list, a gap note and a coverage line.

Every LLM call goes through `ModelPort` (`LLM.md`). Prompt names below refer to files in `backend/prompts/`.

## Core types

```python
class Fact(BaseModel):
    id: str                                  # "f_12"
    kind: Literal["role", "achievement", "metric", "skill_use", "credential",
                  "education", "project", "scope", "other"]
    text: str                                # verbatim quote from the source (whitespace-normalised)
    source: Literal["resume", "context", "answer"]
    node_id: str | None = None               # resume facts: the node quoted
    span: tuple[int, int] | None = None      # char offsets in the node's plain text, or in the context text
    answer_id: str | None = None             # answer facts
    skills: list[str] = []                   # canonical names (rules/canon.py)
    numbers: list[str] = []                  # as written: "40%", "2M", "100,000"
    period: str | None = None                # dates of the enclosing entry

class Requirement(BaseModel):
    id: str                                  # "q_3"
    text: str
    priority: Literal["must", "nice"]
    kind: Literal["skill", "experience", "education", "credential", "domain", "other"]
    terms: list[str]                         # exact JD wording a recruiter would search
    skills: list[str]                        # canonical
    years: int | None = None
    knockout: bool = False                   # e.g. work authorisation, clearance

class ClaimItem(BaseModel):
    requirement_id: str
    state: Literal["met", "confirm", "gap"]
    match: Literal["direct", "equivalent", "adjacent", "none"]
    fact_ids: list[str]
    rationale: str                           # <= 160 chars
    gap_suggestion: str | None = None        # <= 120 chars, gaps only

# A yes_no card is answered yes, no, or "something else": a short note (<= 300 characters) the
# user types in the suggestion box. A note is their own claim ("used it in a course project") and
# counts as a yes unless it says they lack the skill or are still learning it; it can still only
# reach the skills row, never a job's bullets. A number card takes a positive number
# (0 < n <= 1e9) or the same kind of note ("about 12 teams"): a note is the user's own words and
# goes to the writer as a fact unless it says there is nothing to claim; its numbers still pass
# the number check.
class Card(BaseModel):
    id: str
    type: Literal["yes_no", "number", "short_text", "keywords"]  # keywords: the picker (D-88)
    options: list[KeywordOption]  # keywords only: {term, requirement_id, priority, gain}
    question: str                            # <= 120 chars, second person, no jargon
    why: str                                 # <= 100 chars: what it unlocks on the page
    unit: str | None = None                  # number cards: one of an allow-list
    context: str | None = None               # metric / ownership cards: the bullet, as written
    hint: str | None = None                  # <= 100 chars: a generic example of an answer
    key: str                                 # reuse key, see "Saved answers"
    requirement_id: str | None = None
    node_id: str | None = None               # metric / ownership cards
    value: float                             # ranking score
```

## Fact rules (enforced in code)

1. **Anchoring.** A `resume` or `context` fact's `text` must occur in its source after whitespace normalisation, and `span` must point to it. Unanchored facts are dropped and logged. They are never "fixed".
2. **Canonical skills.** Skills are normalised with `rules/canon.py`: an alias table seeded from `WRITING_RULES.md` canonical spellings. Unknown skills are kept as written.
3. **Answers are facts.** A confirmed card answer becomes a fact with `source="answer"` and `text` built from code-chosen words and the value: the bullet (`context`) for metric and ownership cards, the code-built question otherwise. Never from model-worded text. For example, `About "Built a billing service": about 12 teams`.

## Ingest graph: the facts step

Runs after the replica is `ready` or accepted.

- `extract_facts` (prompt `extract_facts`, role `extract`): input is the visible content tree as `id: text` lines. Output is facts with `node_id` and a verbatim quote, then anchored by code. One call per resume.
- Facts are stored against the resume and reused by every tailor run.

## Tailor graph

```mermaid
flowchart TD
  S[load: base document's current version, facts, saved answers] --> J[analyze_jd]
  S --> CF[context_facts]
  J & CF --> CM[claim_map]
  CM --> GC[guard_claims]
  GC --> K{cards?}
  K -- yes --> ASK[ask_cards: interrupt] --> ANS[apply_answers] --> W
  K -- no --> W[write_edits]
  W --> V[verify]
  V -- failures --> FX[fix_once] --> V2[verify again; drop still-failing ops]
  V -- ok --> AP
  V2 --> AP[apply ops: new version]
  AP --> C[compile]
  C --> F{fits original page count, no orphans?}
  F -- no --> T[tighten_once, then hide lowest-value bullets] --> C2[compile]
  F -- yes --> G[finalize: gap note, coverage, changes]
  C2 --> G
```

### Nodes

| Node | Model role / prompt | What it does | Guards |
| --- | --- | --- | --- |
| `load` | — | Forks a new tailored document from the base document's current version, and loads resume facts and the user's saved answers | — |
| `analyze_jd` | `extract` / `analyze_jd` | JD → `Requirement[]` (must/nice, exact terms, years, knockouts) | `terms` must occur in the JD text; otherwise they're dropped |
| `context_facts` | `extract` / `extract_facts` | Context text → facts (`source="context"`) | Anchoring |
| `claim_map` | `plan` / `claim_map` | Requirements × facts × saved answers → `ClaimItem[]`, plus `Card[]` candidates, plus gap suggestions | — |
| `guard_claims` | code | Downgrades any `met` item whose facts don't contain the requirement's skill, or an allowed equivalent (below), to `confirm` if `adjacent`, else to `gap`. Drops card candidates already answered in saved answers. Ranks and caps cards at 5 | Deterministic |
| `role_match` | `plan` / `role_match` (D-87) | The posting's exact title, which header line is the person's headline, and whether the resume's role is `same`, `related` or `different` | Code decides: **rename** the headline to the posting's title when `same`, the title occurs in the posting, the headline is a short title line (≤ 6 words, no separators) and ≥ ½ of must-haves are met; **refuse** the run (`role_mismatch`) when `different` and no must-have is met; a `different` role with some must-haves met is tailored and the studio warns; otherwise nothing |
| `ask_cards` | — | `interrupt({cards})`. The API exposes them. Before pausing, it schedules a `resume_cards` job with `run_after = now + CARD_TIMEOUT_S`; if the run is still awaiting when that job fires, it resumes with every card skipped. The user's answers resume it sooner | Skip = no claim |
| `apply_answers` | code | Answers → facts + saved answers. Items go from `confirm` to `met` on yes or a value, and from `confirm` to `gap` on skip or no | — |
| `write_edits` | `write` / `tailor_edits` | Visible tree + facts + `met` items + **targets** (D-87: for each met requirement whose posting terms no bullet uses, the exact term and the bullet whose own fact shows it, with the long form (abbreviation) pair when the bullet uses the other form) + style hints + writing rules → `EditOp[]` | Schema |
| `verify` | code + `verify` / `verify_support` | Checks every op (below) | — |
| `fix_once` | `write` / `tailor_fix` | Failing ops plus their reasons → corrected ops. One round | Ops that still fail are dropped, so the original text stays |
| `job_wording` | code (`tailor/mirror.py`, D-86) | For each `met` requirement whose JD terms aren't on the page, adds the posting's own term to the best-fitting skills row when a cited fact shows it (same skill, or a listed specific → general equivalent). Short skill names only (≤ 4 words), one term per requirement, never a new row or section. Folded into the writer's op on that row, else a new `rewrite_skills_row` op | Re-vetted by `vet`; a failing addition is dropped and the writer's op stands |
| `apply` | code | Applies ops → new document version with `Change` records | `docmodel/validate.py` |
| `compile` | compile worker | PDF + layout map | — |
| `fit` | code (+ `write` / `tailor_tighten`) | See "Fit" | — |
| `finalize` | code | Gap note, coverage line, run summary, cost | — |

### Allowed equivalence

A requirement skill is `equivalent` to a fact skill only when both are the same canonical id, or the pair is listed in `rules/canon.py:EQUIVALENTS` going **specific → general**: Pinecone → vector database, FastAPI → REST APIs, PyTorch → deep learning frameworks.

General → specific is never equivalent: "vector database" does not imply Pinecone. The LLM may *propose* equivalents in `rationale`. Only the table makes them pass `guard_claims`. Adding to the table goes through review with `truth-auditor`.

### Card ranking and limits

- **Candidates:**
  - `confirm` items, where an adjacent skill exists and the requirement is a must or nice;
  - **metric** cards for the 3 most relevant bullets with no number;
  - **ownership** cards when a top bullet's verb is ambiguous (helped/worked on/contributed).
  - Metric and ownership cards are asked only about visible **bullets** with at least 4 words that are not skill terms. Never about skills rows, entry lines, paragraphs or tech lists.
- `value = priority_weight (must 3, nice 1) × relevance (0–1 from claim_map) × novelty (0 if the key is already answered)`.
- Ask at most **5**. Ties go to must-haves, then metrics.
- **What a yes is worth** (D-86): a yes/no skill card whose yes would put the posting's term on the page (through `job_wording`) says so in its `why`, with the ATS match points it adds: "A yes adds “Kubernetes” to your resume: ATS match +8." Computed by the same code as the meter. No promise when a yes can't land the term (the requirement wants years or professional use, or its term isn't a short skill name the card's skill stands for).
- Questions are plain-language and second person, with no leading wording. Write "Have you used Kubernetes, even in a side project?", not "You have Kubernetes experience, right?".
- A metric card says what kind of number helps (how many, how much, how fast), shows the bullet as `context`, and gives a generic `hint`.
- **Wording** (`card_wording`, role `plan`, one call when a metric or ownership card is asked): the model words those questions; code keeps its own wording when the model's has a digit, names a technology the bullet doesn't, or gives a unit outside the allow-list, and on a model failure (D-78). The wording is display text only.
- A number answer needs a unit: the card's `unit`, or the user picks one and the answer is sent as their words ("40%", "12 teams"). A bare number with no unit makes no fact.
- An answer about one bullet (metric, ownership) may only be cited by a `rewrite_bullet` of that same bullet; anything else is dropped as `unanchored`.

### Verification (in order)

1. **Legality:** `docmodel/validate.py` (op allowed on the target, not pinned, no locked field, cites present).
2. **Numbers:** every number token in new text appears in a cited fact. Rounding down is allowed ("~100K" from "100,000"). Inflating is not.
3. **Skills/tools:** every technology term in new text (detected loosely by `canon.mentions`) maps to a cited fact skill or an allowed equivalent. Fact support uses the strict `canon.supports` (D-44).
4. **No identity drift:** new text must not name an employer, title, degree or date that isn't in the cited facts.
5. **Writing rules:** `rules/linter.py` on AI-written text (`WRITING_RULES.md`). Errors fail the op; warnings are recorded.
6. **Support check:** `verify` / `verify_support`, one batched call. For each op, "do the cited facts support every claim in this text?" → `{op_id, supported, unsupported_spans[]}`.

### Fit

- The target is the page count of the **base version the run forked from**, and **no AI-written bullet may end with a last line of 3 words or fewer**. Line counts come from the layout map.
- **Over the target or orphaned:** a single `tailor_tighten` call shortens only AI-written bullets, longest first. Then recompile.
- **Still over:** hide bullets in order of lowest value (supports no `met` must-have, then the oldest entry first), up to 6 hides, recompiling once at the end. Every hide is a `Change` the user can reject.
- Still over after that: finish anyway, and flag "1 line over" in the result. Never shrink fonts or margins automatically.

### Gap note and coverage

```python
class GapNote(BaseModel):
    must: list[GapLine]       # requirement text + suggestion
    nice: list[GapLine]
    skipped: list[GapLine]    # cards the user skipped or answered "no"
class Coverage(BaseModel):
    must_met: int; must_total: int; nice_met: int; nice_total: int
```

Nothing in the gap note ever appears on the page.

## Saved answers (profile)

Answers persist per user, keyed so later runs reuse them:

| Card kind | Key |
| --- | --- |
| Skill confirmation | `skill:<canonical>` |
| Metric on a bullet | `metric:<resume_id>:<node_id>` |
| Ownership on a bullet | `own:<resume_id>:<node_id>` |

Users can view, edit and delete saved answers (`API.md` → `/v1/profile/answers`). A deleted answer stops being a fact in future runs.

## Failure policy

- **Model errors:** `ModelPort` retries according to `LLM.md`. If they're exhausted, the run is `failed` with `error_code` and a user-readable message. No placeholder resume is produced.
- **Invalid structured output:** one repair retry that includes the validation error. If it's still invalid, the run fails.
- **Budget exceeded** (tokens, cost or wall time per run, `LLM.md`): the run fails with `budget_exceeded`.
- **Compile failure** of a tailored version: drop the ops on the nodes named in the LaTeX error, then retry once. If it still fails, the run fails, and the previous version is untouched.
- **Events:** each node writes `run_events` rows `{stage, status, pct, message}` for the WebSocket.

## Prompt contracts

Every prompt file states its inputs, its output schema (the Pydantic model named in the front matter; the port inlines its JSON schema into each request) and these **hard rules**, word for word in the prompt:

- Use only the provided facts. If a claim isn't supported by a cited fact id, don't write it.
- Never output names, companies, titles, dates or degrees except as they appear in the facts.
- Never output LaTeX.
- Output JSON matching the schema, and nothing else.

## Keyword picker (D-88)

After `role_match`, code (`tailor/picker.py`) lists the posting's terms the page doesn't show, for requirements not yet met: must-haves first, at most 16, each with the ATS points it alone adds. Never offered: a requirement with years or professional/production wording (a tick can't show those), a term the user already answered no to, a phrase over 4 words. The list is one `keywords` card (id `kw`), placed first, and yes/no cards about the same requirements are dropped. Each ticked term is saved as `skill:<term>` = yes (reused by later runs) and becomes an answer fact with `skills=[term]`; `apply_picks` marks the requirement `met` citing it. From there the usual guarded paths apply: job wording adds the term to a skills row; the writer may name it elsewhere only where `vet` allows. Unticked terms are never written.
