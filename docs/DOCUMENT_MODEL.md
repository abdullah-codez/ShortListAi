# Document model

Every resume is three things:

- a **content tree** (what it says),
- a **style spec** (how it looks),
- an **adapter** id (which LaTeX template family renders it).

LaTeX is always *generated* from these. It is never the stored source of truth. Every feature (replica, tailoring, studio, export) reads and writes this model.

Code lives in `backend/src/shortlist/docmodel/`. TypeScript types are generated from it (`make types`). Never hand-write a TS mirror.

## Documents and versions

A **document** is a lineage of versions. Each resume has one **base** document, whose version 0 is the replica. Each tailor run creates one **tailored** document, forked from the base document's current version. The user can promote any version to be the new base ("Use as my base resume").

```python
class DocumentVersion(BaseModel):
    schema_version: int = 1      # bump + add an upgrader in docmodel/upgrade.py when tree/style shape changes
    document_id: UUID
    resume_id: UUID              # the uploaded resume this lineage started from
    kind: Literal["base", "tailored"]
    version: int                 # base v0 = replica from ingest; +1 per mutation
    parent_version: int | None
    tree: ContentTree
    style: StyleSpec
    created_by: Literal["ingest", "tailor", "studio"]
    run_id: UUID | None          # tailor run that produced it, if any
    changes: list[Change] = []   # AI changes carried by this version (see "Change tracking")
```

Versions are immutable. Every tailor run and studio mutation creates a new version, which gives free undo/redo and history.

## Content tree

```python
NodeKind = Literal["document", "header", "contact", "section", "entry",
                   "bullet", "paragraph", "skills_row", "raw"]

class Run(BaseModel):            # inline text run
    text: str
    bold: bool = False
    italic: bool = False
    underline: bool = False
    color: PaletteColor | None = None   # None: the document's text colour
    url: str | None = None

PaletteColor = Literal["gray", "navy", "blue", "teal", "green", "maroon", "purple", "subtitle"]
# "subtitle" is the light gray of a Google Docs subtitle (#666666); the studio offers it as a
# text style, not a swatch.
# Fixed hex values in docmodel/palette.py. A run renders, outermost first:
# \textbf, \textit, \href, \textcolor{slc<name>}, \uline (ulem, loaded only when used).
# The colour sits inside the link so it beats hyperref's link colour.

class Node(BaseModel):
    id: str                      # stable, never reused (see IDs)
    kind: NodeKind
    fields: dict[str, str] = {}  # per-kind fields, below
    runs: list[Run] = []         # bullet / paragraph text
    items: list[str] = []        # skills_row items, entry tech list
    latex: str | None = None     # raw nodes only
    children: list["Node"] = []
    hidden: bool = False         # rendered nowhere, kept in tree; tailoring hides, never deletes
    pinned: bool = False         # user-set; tailoring must not touch
    origin: Literal["upload", "tailor", "user"] = "upload"
    evidence: list[str] = []     # fact ids cited (tailor-written text only)
    field_styles: dict[str, FieldStyle] = {}  # user look of a whole text field, below

class FieldStyle(BaseModel):     # how one text field looks, on top of the template
    bold: bool | None = None     # None: as the template draws it; False: not bold even if it would be
    italic: bool | None = None
    underline: bool = False
    color: PaletteColor | None = None
# Allowed keys per kind (STYLED_FIELDS): header `name`; contact `text`; section `title`;
# entry `title`, `org`, `location`, `dates`, `subtitle`; skills_row `label`. A style equal to
# the default is never stored. Adapters wrap the field's text, innermost first: \uline,
# \textcolor{slc<name>}, \textit/\textup, \textbf/\textmd. Tailoring never writes it; only
# the user does (`edit_fields.styles`).

class ContentTree(BaseModel):
    root: Node                   # kind="document"
```

### Kinds and fields

| Kind | Parent | Fields | Locked for tailoring |
| --- | --- | --- | --- |
| `header` | document | `name` | `name` (the whole header subtree) |
| `contact` | header | `type` ∈ email, phone, location, link, text; `text`; `url` | all |
| `section` | document | `title`; `list` (optional, `number`: its own bullets are numbered); `type` ∈ experience, education, projects, skills, summary, certifications, awards, publications, leadership, custom | `title`, `type`, position |
| `entry` | section | `title`, `org`, `location`, `dates`, `subtitle`, `url`, `list` (optional, `number`: its bullets are numbered; absent means bullets), plus `items` (tech list) | all fields; `items` only via `rewrite_tech` |
| `bullet` | entry or section | `runs` | none (rewritable) |
| `paragraph` | section (summary, custom) | `runs` | none (rewritable only in a summary section) |
| `skills_row` | section (skills) | `label`, plus `items` | `label`; `items` only via `rewrite_skills_row` |
| `raw` | any | `latex` | all (tailoring never edits raw) |

For education entries, the degree goes in `title`, the institution in `org`, the graduation date in `dates`, and GPA/honours in `subtitle`.

### IDs

- Ingest assigns hierarchical ids: `header`, `c1…` (contacts), `s1…` (sections), `s2.e1` (entries), `s2.e1.b3` (bullets), `s4.r2` (skills rows), `s1.p1` (paragraphs, D-49).
- Nodes created later get `n_<ulid>`.
- Ids never change when a node moves, and they are never reused after a delete.

## Style spec

```python
class FontRef(BaseModel):
    family: str                  # id from backend/fonts/fonts.yaml
    original_name: str | None    # font name read from the PDF
    match: Literal["exact", "metric", "closest", "chosen"]   # how family was picked

class Slot(BaseModel):           # one side of one entry row
    fields: list[Literal["title", "org", "location", "dates", "subtitle", "items"]]
    separator: str = ", "
    bold: bool = False
    italic: bool = False
    smallcaps: bool = False
    size_pt: float | None = None

class EntryRow(BaseModel):
    left: Slot
    right: Slot | None = None    # right-aligned (usually dates or location)

class StyleSpec(BaseModel):
    adapter: str                 # "jakes" | "generic" | ...
    adapter_params: dict = {}    # validated by the adapter's params model
    page: PageSpec               # size: letter|a4; margins_pt: top, bottom, left, right
    fonts: FontSpec              # body, heading, name: FontRef; base_size_pt, name_size_pt, heading_size_pt
    colors: ColorSpec            # text, heading, rule, link (hex)
    header: HeaderSpec           # align: center|left; name bold/smallcaps; contact_separator; contact_lines: 1|2
    heading: HeadingSpec         # case: upper|title|smallcaps|as_is; bold; rule: none|below|above;
                                 # rule_weight_pt; space_before_pt; space_after_pt
    entry_rows: list[EntryRow]   # 1-3 rows describing every entry's heading
    bullets: BulletSpec          # glyph: "•"|"–"|"◦"|"▪"|"none"; indent_pt; item_sep_pt; size_pt;
                                 # bold_keywords: bool (user bolds terms inside bullets)
    skills: SkillsSpec           # label_bold; label_suffix ":"; separator ", " | " | " | " · "
    links: LinkSpec              # style: plain|underline|colored; show_protocol: bool
    spacing: SpacingSpec         # line_spread; section_gap_pt; entry_gap_pt
    raw_preamble: str | None = None   # user's own preamble edits, kept verbatim
```

Lengths and sizes are PDF points (bp, 1/72 in), the unit measured from PDFs; adapters emit `bp` (D-53). Every numeric field has bounds in the Pydantic model. Margins are 18–72 pt, base size 8–13 pt, and so on. The replica engine and the style panel can't produce an invalid spec.

## Adapters

An adapter turns `(tree, style)` into LaTeX and parses its own LaTeX back. Adapters live in `backend/src/shortlist/adapters/<id>/`.

```python
class Adapter(Protocol):
    id: str
    tier: Literal["A", "generic"]
    params_model: type[BaseModel]

    def render(self, tree: ContentTree, style: StyleSpec) -> RenderedTex: ...
    def parse(self, tex: str, base: DocumentVersion) -> ParseResult: ...
    # Tier A only (PageModel lives in docmodel/pagemodel.py, D-58):
    def fingerprint(self, page: PageModel) -> float: ...          # 0..1 confidence
    def extract(self, page: PageModel) -> tuple[ContentTree, StyleSpec]: ...

class RenderedTex(BaseModel):
    tex: str
    line_map: dict[str, tuple[int, int]]   # node id -> (first_line, last_line), 1-based
```

The **generic adapter** (`adapters/generic/`, D-63) is the Tier B target: single-column layouts that match no known template. It renders through `shortlist-generic.cls` and every StyleSpec field except `bullets.bold_keywords` changes its output. Its body grammar is Jake's, so one parser reads both. One addition: an entry with an empty heading row (a project with no org) prints only the rows that have text, as `
esumeEntryHead{a|b|c}{left}{right}` then `
esumeEntryRow{..}{..}{..}`, where the letter names the row whose cell styles apply, instead of a blank line (D-83).

### Rendering contract

1. **Markers.** Every bullet, paragraph, skills row and contact is rendered on **one line** ending in `%@n:<id>`. Entries and sections are wrapped in `%@begin:<id>` … `%@end:<id>` lines. The compile worker uses these to build the layout map. **Spans:** for every one-line node the adapter also reports the columns of the node's content on its marker line (`RenderedTex.spans`, carried in the compile payload). The worker wraps exactly that content in position marks; the content must not start or end with a space and must not contain the marker (D-56).
2. **Escaping.** All text goes through `escape_latex()`. URLs go through `href_target()` and `href_display()`, and email addresses through `mailto_target()` (`adapters/escape.py`, ported from v1 with the R1 and R2 fixes; see `MIGRATION_FROM_V1.md`). `href_target()` returns no target for schemes other than http, https, mailto and tel, and the adapter then renders the text unlinked (D-39, D-45). `escape_latex()` turns line breaks into spaces and refuses other control characters (`UnrenderableText`), so ingest must normalise them (D-45). Templates never call `|safe` on user text.
3. **Hidden nodes** are not rendered at all, not even commented out.
4. **Determinism.** The same input produces byte-identical output: no timestamps, no unordered iteration.
5. **Fonts** load through `fontspec` with explicit paths from `fonts.yaml`, never by system font lookup. The family's files are copied into the compile job as `fonts/<family id>/…` and declared with `adapters/fontspec.py` (`Path=./fonts/<id>/`, optical sizes and small caps included, D-52).
6. **No shell escape, no `\input` of user paths, no `\write18`.** Templates are reviewed against `SECURITY.md`.

### Parsing contract (code-pane round-trip)

`parse()` reads LaTeX that the adapter generated and the user may have edited:

- Lines between markers that match the adapter's macro grammar (for example `\resumeItem{…}`) update that node's fields or runs. The node becomes `origin="user"`.
- A marked region that no longer matches the grammar becomes a `raw` node holding the user's LaTeX verbatim, and keeps the same id. It still moves as a unit. Tailoring never edits it.
- New unmarked lines inside a section become a new `raw` node at that position.
- Preamble changes relative to the generated preamble are stored in `style.raw_preamble`. Only added lines are accepted: changing or deleting a generated line is rejected (the style panel owns those), D-59.
- Unbalanced braces or environments **reject the whole edit** with line and column. The document is unchanged.
- **Stability test:** `render(parse(render(doc))) == render(doc)` for every adapter and every corpus document.

## Edit operations (tailoring only)

The tailoring writer returns a list of these. `docmodel/validate.py` rejects any op that breaks a rule. There is deliberately **no op that writes a locked field**.

```python
class EditOp(BaseModel):
    op_id: str
    op: Literal["rewrite_bullet", "add_bullet", "move", "hide",
                "rewrite_skills_row", "rewrite_tech", "rewrite_summary", "suggest",
                "rewrite_headline"]
    node_id: str | None = None
    parent_id: str | None = None   # add_bullet, move
    after_id: str | None = None    # add_bullet, move (None = first)
    text: str | None = None        # rewrite_bullet, add_bullet, rewrite_summary, rewrite_headline
    items: list[str] | None = None # rewrite_skills_row, rewrite_tech
    cites: dict[str, list[str]] = {}   # "text" or item -> fact ids
    reason: str                    # <= 140 chars, shown in the change list
    suggestion: dict | None = None # suggest only: {type: "section_order"|"add_section"|"other", ...}
```

| Op | Allowed target | Rules |
| --- | --- | --- |
| `rewrite_bullet` | `bullet`, not pinned | `cites["text"]` is non-empty; text is 1–300 chars; cited facts come from the bullet's own entry or from no entry (D-50) |
| `add_bullet` | parent is an `entry` | `cites["text"]` is non-empty; the cited facts are not already the basis of a visible bullet in that entry, and come from that entry or from no entry (D-50) |
| `move` | a `bullet` (within its own entry) or an `entry` (within its section) (D-50) | Reorder only. No section moves. Pinned nodes, and entries holding pinned bullets, don't move |
| `hide` | `bullet` or `entry` | Never `header`, `contact` or `section` |
| `rewrite_skills_row` | `skills_row` | Every **added** item cites a fact. Removed items are allowed and shown in the diff |
| `rewrite_tech` | `entry.items` (an existing tech list) | Same as skills; added items cite facts from that entry or from no entry (D-50) |
| `rewrite_summary` | `paragraph` in a section of type `summary` | Only if the user's resume has a summary; never creates one |
| `rewrite_headline` | the header's `contact` of type `text` (the title line under the name) | D-87, the only edit to a header field: set to the posting's exact title by the role check (`tailor/role.py`), ≤ 80 characters, cites the met must-haves' facts. Never an entry's job title; never creates a headline |
| `suggest` | — | Never applied. Shown to the user as a one-click suggestion |

Across every op: a pinned node and everything inside it is untouched, and each (node, aspect) changes at most once per batch (D-50). Inline formatting: writers return plain text. `**term**` marks are converted to bold runs only when `style.bullets.bold_keywords` is true. Otherwise they are stripped.

## Studio operations (user)

The user can do everything tailoring can't. Users own their document.

`move` (any node, including sections) · `edit_fields` (including locked fields; `styles` sets or, with a default style, clears a field's `FieldStyle`) · `edit_runs` · `insert` · `delete` · `hide` / `unhide` · `pin` / `unpin` · `set_style` (partial StyleSpec) · `set_adapter` (to the generic adapter it keeps `adapter_params.entry_rows` without their styling; to Jake's, Jake's own layouts) · `replace_tex` (code pane → `parse()`) · `accept_change` / `reject_change` (by `op_id`).

A link the user sets (`Run.url`, a contact's or entry's `url`) must be http, https, mailto or tel, or have no scheme; anything else is refused (`link_scheme`), never rendered unlinked in silence. The exact op shapes, the document root and header being fixed, and the drop constraints from `STUDIO.md` are in D-49 and `docmodel/validate.py`. A batch is one new version; if any op fails, nothing is applied.

## Change tracking

A tailor run writes a new version with its ops **applied**. It also records one `Change` per op: `{op_id, op, node_id, before, after, cites, reason, status: "pending"}`.

- The studio highlights pending changes.
- `reject_change` restores `before` in a new version.
- `accept_change` marks it accepted.
- Export treats pending as accepted.
- A studio edit to a changed node marks that change accepted, with the user's edit on top.
- `before`/`after` hold just the part an op changed (D-49), so `reject_change` can restore it exactly.
