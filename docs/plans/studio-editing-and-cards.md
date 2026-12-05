# Plan: clearer cards and richer studio editing

Status: **plan only, not built yet** (2026-12-05). Nothing gets implemented until the user reviews it and says so.

## Context

The user ran the local stack against real DeepSeek. The replica looks nearly identical to the original, but two things fall short:

- **Cards are vague and the wrong type.** Screenshots show `Can you put a number on this: "Python Java SQL"?` and `… "FastAPI Flask Spring Boot REST APIs HTML/CSS/JS"?`. These quotes are **skills rows**: `node_text()` (`docmodel/text.py`) joins `items` with spaces. `build_cards` (`tailor/claim_map.py:274`) picks any resume node behind a `met` claim that has no number in its facts, whatever kind the node is. The number box takes `-12` and won't accept a qualifier such as "about 12 teams".
- **The studio can't format text.** There's no bold, italic, underline, colour or links on selected text, no way to add or delete bullets from the UI, no numbered lists, and the contacts don't look or act like links.

What the code already supports (so the plan reuses it and doesn't rebuild it):

| Already there | Where |
| --- | --- |
| `Run` has `bold`, `italic`, `url` (no underline, no colour) | `docmodel/models.py:110` |
| Renderer writes `\textbf`, `\textit`, `\href` per run; parser reads them back | `adapters/jakes/render.py:123`, `adapters/jakes/parse.py:244` (the generic adapter subclasses `_Renderer`) |
| Contacts get linked already: an email becomes `mailto:`, a link uses its text, and any `url` field wins | `render.py:138` |
| …but both adapters load `hyperref` with `hidelinks`, and the studio preview is a pdf.js canvas, so links look like plain text and nothing in the preview is clickable | `jakes/template.tex.j2:18`, `compile/shortlist-generic.cls:12`, `web/src/studio/Preview.tsx` |
| `InsertOp`, `DeleteOp`, `EditRunsOp`, `EditFieldsOp` (`""` clears a field) exist and are validated | `models.py:454-482`, `validate.py:486`, `apply.py:381` |
| `StyleSpec.colors` (text/heading/rule/link) and `links.style` (plain/underline/colored) exist, but the style panel doesn't expose them | `models.py:271,319` |
| **Bug:** the outline editor saves `runs: [{ text }]`, so editing any bullet throws away its bold, italic and links | `web/src/studio/Outline.tsx:199` |

Invariants that apply here: no claim without a fact, and a skipped card means "don't claim" (REVISED §1.1). Tailoring never edits locked fields, but **the user may edit anything**. The LLM never writes LaTeX. Style changes come only from the user or the replica engine. `make eval-replica` and `make eval-tailor` must not regress (fabrications, trap_hits and locked_drift all stay 0).

---

## Part A: Cards

### A1. Ask metric and ownership questions about achievement bullets only

**Backend (`tailor/claim_map.py`, `tailor/runner.py`)**
- `build_cards` gains a `card_nodes: Mapping[str, str]` argument (node id → bullet text). `_plan` builds it from `base.tree` in `runner.py:190`: visible nodes of kind `bullet` only, which excludes skills rows, entries (title/org/dates lines), paragraphs, raw nodes and contacts. It also skips bullets with fewer than 4 words (named constant `MIN_CARD_WORDS`) and bullets that look like a tech list (comma or space separated, with ≥ 60% of tokens being canonical skill terms per `canon.find_terms`; named constant).
- Metric and ownership cards are built only for nodes in `card_nodes`. Ranking (`node_rel`) and the caps (`METRIC_CARDS`, `MAX_CARDS = 5`) stay as they are.
- Better code-built wording, which is also the fallback for A3:
  - `question`: "Can you add a number to this bullet: how many, how much or how fast?" (≤ 120 chars, no quote inside).
  - New `context`: the bullet's own text, from `_snippet`, shown separately.
  - New `hint`: a generic, obviously illustrative line, e.g. "For example: users, teams, hours saved, % faster. Rough is fine ('about 40%')." Per web.md, hints are never plausible claims about this user.

**Contract (update the spec first):** `Card` in `tailor/types.py` gains `context: str | None` (≤ 160) and `hint: str | None` (≤ 100). Update `docs/API.md` (card JSON) and `docs/TAILORING_PIPELINE.md` (the Card block at line ~46 and "Card ranking and limits" line ~122: bullets only). Run `make types`.

### A2. Number cards: a "Something else" note, and no negative or absurd numbers

**API validation (`api/routes/tailor.py::_checked`)**
- A number value must be finite and fall in `0 < v ≤ METRIC_MAX` (named constant `1_000_000_000`). That rejects `-12`, `0`, `NaN` and `1e300` with `400 invalid_input`.
- New: a number card also accepts a string note (`0 < len ≤ NOTE_MAX`, 300), the same shape as yes/no cards. A note that starts with a negative number (`^\s*-\s*\d`) is rejected.

**Facts (`tailor/facts.py`)**
- `answer_fits_key("metric:…")` accepts a finite positive number or a string of ≤ 300 chars.
- `answer_fact` for a metric **note** makes a fact only if `NOT_A_CLAIM` doesn't match ("not measured" or "no idea" make no claim) **and** `numbers_in(note)` is non-empty. A note with no number, such as a correction like "that's actually a skills list", makes **no fact**. That's the safe default: the user fixes the text in the studio. The fact has kind `metric`, `numbers=numbers_in(note)`, and its text is the user's own words.
- **Fact text is built from code-chosen words only:** `f'{context} — answer: {said}'`, where `context` is the bullet text the code picked. It never includes the card's display question. This matters once A3 lets the model word questions: a model-worded question could carry a number or a skill name, and `number_problem` reads `numbers_in(f.text)` while `skill_shown` reads `f.text`. Saved answers store this code-built anchor in `saved_answers.question` (no schema change).
- `runner._answer_card` takes the card type from the **key prefix** (`metric:` → `number`), not from the value's Python type. Today a string metric answer would turn into a `short_text` card with kind `skill_use`.

**Writer:** a new prompt version, `tailor_edits.v3.md` via `/prompt-change`, adds one line: "Keep the user's qualifier (about, ~, over) when a number comes from an answer." Nothing else in the prompt changes. `number_problem` (`checks.py:40`) already stops anything above the answered figure.

**Web (`web/src/flow/Cards.tsx`)**
- Number card: the input gets `min` above 0, `inputMode="decimal"`, and Save is disabled for ≤ 0 or non-finite values. Add a "Something else" button and textarea, the same as yes/no, labelled "Tell us in your own words, e.g. 'about 12 teams' or '~40% faster'".
- Show `card.context` as a quoted, muted block under the question, and `card.hint` below it.

### A3. The model words the question; code still decides who gets asked

- New prompt `backend/prompts/card_wording.v1.md`, role `plan`. Input: the ≤ 5 chosen cards (type, bullet text, the JD requirement text). Output: `{card_key, question ≤ 120, hint ≤ 100, unit ∈ allow-list | null}`. The prompt must include the four hard rules word for word (tailoring rules). Examples in it are synthetic.
- Code guards, applied per card; if any fails, the code wording from A1 stays:
  1. `card_key` must be one that the code already chose. The model can't add, drop or reorder cards.
  2. The question has **no digits**.
  3. Every technology term `canon.find_mentions` finds in the question or hint must already be mentioned in the bullet.
  4. The unit must be in the allow-list `{"%", "x", "users", "people", "teams", "hours", "days", "$"}` or null.
- A model failure here is logged and the code wording is kept. This is UI wording, not resume content, so invariant 6 isn't touched. Record it as a `DECISIONS.md` line.
- Update `docs/LLM.md` (new prompt, role, and that it counts toward the run budget) and `TAILORING_PIPELINE.md`.

### Part A tests
- Unit: `build_cards` never makes metric or ownership cards for a skills row, an entry, a paragraph or a tech-list bullet, but does for an achievement bullet. `_checked` rejects -12, 0, NaN, 1e12 and a "-5" note, and accepts 12 and "about 12 teams". `answer_fact`: "about 12 teams" gives a fact with `numbers=["12"]`; "not measured" gives None; "it's a skills list" gives None. `_answer_card` with a string metric answer gives a `number` card.
- §1 tests (deterministic): (a) answer "about 12" plus a scripted writer edit that says "15" → `number_problem` drops the edit and the original text stays. (b) A scripted model question containing "5" or an unrelated skill → code wording is used, and the answer fact's text contains no model wording. (c) A skipped number card makes no fact.
- Integration: POST `/cards` with a note answer on a number card → 202 → the write job uses it (`FakeModelPort`).
- Vitest: the Number card's Something-else flow; Save disabled for "-12".
- `make eval-tailor`: fabrications, trap_hits and locked_drift stay 0, and mean cost stays ≤ $0.10 with A3 on.
- Review: one `truth-auditor` pass for PR 1 and one for PR 2.

---

## Part B: Studio editing

### Contract changes (`docs/DOCUMENT_MODEL.md` first, then `docs/STUDIO.md`, `docs/API.md` (ops), then `make types`)

| Change | Model |
| --- | --- |
| Underline | `Run.underline: bool = False` |
| Text colour | `Run.color: PaletteColor \| None = None`. `PaletteColor = Literal["gray", "navy", "blue", "teal", "green", "maroon", "purple"]`. `None` means document text colour. Fixed hex values live in one table, `docmodel/palette.py` |
| Numbered list | `fields["list"] = "number"` allowed on `entry` and `section`. Absent means bullets, so existing trees and goldens are unchanged. `Node._per_kind` refuses any other value. `EditFieldsOp` with `{"list": ""}` switches back to bullets |
| Link targets | `Run.url` and contact/entry `url` must use http, https, mailto or tel, or have no scheme. Today a bad scheme silently renders unlinked; now it's refused loudly with `InvalidOp`. The check lives in `docmodel/validate.py`, because `docmodel` may not import `adapters`. A test asserts it agrees with `href_target` on a shared list |

All of these are optional and additive. `schema_version` stays 1 and no upgrader is needed. Tailoring is unaffected: no `EditOp` writes them, and none can write fields. `node_text` ignores `list`, and run marks never enter facts.

### B1. Bold, italic, underline on selected text (feature 5)

- **Adapters** (`jakes/render.py::_Renderer.runs`, which the generic adapter inherits): the nesting order is fixed for determinism: `escape → \uline → \href → \textcolor → \textit → \textbf`. Underline uses `ulem`'s `\uline` (it breaks across lines, unlike `\underline`). Load it with `\usepackage[normalem]{ulem}` **only when some visible run is underlined**, via a template flag like the existing `needs_amssymb`, so existing goldens stay byte-identical. If `links.style == "underline"` and the run is underlined, underline once.
- **Parser** (`parse_runs`, `parse.py:244`): also accept `\uline{}` and `\textcolor{slc…}{}` in that order. This keeps the render → parse round trip for the read-only code pane and `replace_tex`.
- **Web:** replace the outline's text editor for bullets and paragraphs with a small rich editor and a toolbar (**B I U**, link, colour). Recommended: **TipTap** (MIT) with only Document, Paragraph, Text, Bold, Italic, Underline, Link, TextStyle and Color, one paragraph per editor, Enter to save, Esc to cancel. Write the converter `runs ↔ editor JSON` as pure functions in `web/src/studio/runs.ts`. Merge adjacent runs with the same marks so a save that changes nothing sends no op. This also fixes the bug where saving dropped marks. Show bullets in read mode with their formatting (spans).

### B2. Links on any selected text, and contacts that are clickable (feature 3)

- **Any text:** a toolbar Link button opens a popover (URL field, Apply, Remove). Validation happens client-side (the same scheme rule) and server-side (above). The result is `Run.url`.
- **Contacts:** `HeaderBlock` (`Outline.tsx:235`) gets a link field per contact that sends `edit_fields {url}`; `""` removes it. Email and link types are already linked automatically; the field shows the effective target.
- **Visible in the PDF:** expose the existing `links.style` (plain / underlined / coloured) in the style panel. The default stays at what the replica extracted ("format belongs to the user").
- **Clickable in the preview:** in `Preview.tsx`, read `page.getAnnotations()` (pdf.js) and place an absolutely positioned `<a target="_blank" rel="noopener noreferrer">` over each link. A plain click still selects the node; the link is a small ↗ badge that shows the URL on hover, so selection isn't broken.

### B3. Font colour (feature 4): scope decision

Recommendation: **both, with a deliberately small surface.**
- **Selected text:** a palette of 7 swatches plus "default" in the toolbar → `Run.color`. Rendered as `\textcolor{slc<name>}{…}`. Only the colours a document uses get `\definecolor`, in sorted order (deterministic; unchanged goldens). Both adapters already load `color`/`xcolor`.
- **Headings or the whole document:** the style panel gets "Heading colour" and "Text colour" swatch rows (the same palette) that send `set_style {colors: {heading, rule}}` / `{colors: {text}}`. **No backend change**, because `ColorSpec` already renders (`render.py:402`).
- Why: a coloured heading is the common, tasteful use and is already supported. Per-run colour covers the "highlight this phrase" case. A fixed palette (no free hex picker) keeps resumes readable and the LaTeX predictable.
- This widens REVISED §7 ("Style panel: … Nothing else") at the user's request. Log it in `DECISIONS.md`.

### B4. Add and remove bullets; bullets ↔ numbers (feature 6)

- **Add:** "+ Add bullet" under each entry's bullets, and under a section's direct bullets. It opens an empty editor first. The `InsertOp` (`kind: bullet`, `runs` from the editor) is sent **only on save with non-empty text**, so the page never gets an empty or placeholder bullet. The placeholder in the box is "Describe an accomplishment". The new bullet goes after the last visible bullet.
- **Delete:** a trash icon per bullet, with an inline "Delete? Yes / No" confirm, then `DeleteOp`. Undo is the existing version revert. Hide stays the non-destructive option next to it.
- **Numbers:** a "• / 1." toggle on the entry (or section) row → `edit_fields {list: "number" | ""}`.
- **Adapters:**
  - Jake's: `\resumeNumListStart`/`\resumeNumListEnd` (`enumerate` with `label=\arabic*.` and the same `leftmargin`/`itemsep` as the item list) are defined in the template only when used. `entry()` and `group("bullet")` choose them by `fields.get("list")`.
  - Generic: the same as an `enumerate` variant in `shortlist-generic.cls`, plus the renderer hook.
  - Parser: the region parser maps the numbered macros back to `list: "number"`.
- **Backend check:** add a test that deleting a node that has a pending tailor change resolves that change, through `_decide_for`/`_stale_moves` in `apply.py`.

### Part B tests
- Unit (docmodel): `Run` accepts underline and palette colours and rejects `#123456` or `"red"`; the `list` field is accepted only on entry/section and only as `"number"`; the URL scheme refusal matches `href_target`; insert/delete/edit_runs keep marks.
- Golden: add `formatting.tex` per adapter, with bold, italic, underline, link, colour and a numbered entry. Created with `--update-golden`, diff explained. **Existing `canonical.tex`, `classic_serif.tex` and `modern_sans.tex` are unchanged.**
- Round trip: render → `ADAPTER.parse` → the same tree for the formatting fixture, both adapters.
- Compile: the formatting fixture compiles under Tectonic `--untrusted`, which proves `ulem`/`enumerate` are in the bundle. Assert there's no `\write18` or `\input` in the output.
- Integration: studio ops over the API (insert, delete, edit_runs with marks, set_style colours) → a new version → compile ok.
- Vitest: the `runs ↔ editor` converter (merge, split, toggle at a selection), link validation, the add-bullet flow (no op until text is entered), the list toggle op shape, and that a link hotspot doesn't swallow selection.
- `make eval-replica`: no regression. Defaults render identically. Run `fidelity-reviewer` once on PR 3.
- Real-browser smoke (built-in browser, local stack): upload → tailor → studio; bold, colour and link a phrase; add and delete a bullet; switch an entry to numbers; set heading colour; export the PDF and check with pdfplumber that the link annotations and text are present.

---

## Order of work (small PRs)

1. **Cards: eligibility, number validation, notes** (A1 + A2). Backend, prompt v3, `Cards.tsx`, specs, types. truth-auditor.
2. **Cards: model wording** (A3). New prompt with guards and fallback. truth-auditor. *Optional: can ship later or be dropped.*
3. **Doc-model and adapter formatting contract** (B contract, plus the B1/B3/B4 LaTeX parts): `Run.underline`/`color`, the `list` field, link-scheme check, renderer and parser, conditional packages, new goldens, compile test. fidelity-reviewer, eval-replica.
4. **Rich inline editor** (B1 web + B3 text colour): TipTap toolbar B/I/U/colour, the runs converter, the fix for the mark-dropping bug.
5. **Links** (B2): link popover, contact URL field, preview link hotspots, link style in the style panel.
6. **Bullets and lists** (B4 web) and **heading/text colour** in the style panel (B3).

PRs 1–2 and 3–6 are independent tracks. 4–6 depend on 3.

## Risks
- **Formatting lost on AI rewrites:** `rewrite_bullet` uses `text_to_runs`, so a tailored rewrite drops the user's marks and links on that bullet. Rejecting the change restores them. Accepted for now; listed in `KNOWN_LIMITS.md`.
- `\uline` inside `\href` under XeTeX: links don't break across lines (already true). Long underlined links may overflow. One line in KNOWN_LIMITS.
- TipTap adds bundle weight; it's loaded only in the studio route.
- Model-worded cards cost one more small call per run. It's measured in eval-tailor and must stay within the $0.10 gate.
- Replica extraction won't detect numbered lists or coloured text from the PDF (KNOWN_LIMITS). The user can set them in the studio.

## Decisions needed from the user (recommendation first)
1. **Model-worded card questions (A3):** yes, with code guards and template fallback (a small extra LLM cost per run) / code templates only.
2. **Editor library:** TipTap (MIT) / hand-rolled contentEditable.
3. **Colour scope:** 7-colour palette on selected text + heading/text colour in the style panel / style panel only / selected text only.
4. **Numbered lists:** per entry or section / one switch for the whole document.
5. **Links' look:** keep the original's look and expose plain/underline/coloured in the style panel / switch contacts to underlined by default.
6. **A metric note with no number** ("it's a skills list") makes no claim and the user fixes the text in the studio / pass it to the writer as free text.

## Verification (end to end)
`make lint typecheck test`, `make eval-replica` (≥ baseline), `make eval-tailor` (fabrications, trap_hits and locked_drift = 0, cost ≤ $0.10), `npm test` in `web/`, then the browser smoke above on the local stack with real DeepSeek. The cards for the user's resume should no longer quote skills rows, and `-12` should be refused.
