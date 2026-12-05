Partly superseded by REVISED.md.

# Replica engine

The replica engine turns an uploaded PDF into the base document's version 0: a content tree plus a style spec that, rendered by an adapter, **looks like the original**. It then proves the likeness by rendering and comparing.

It runs once per upload. It is deterministic, except for the optional LLM role labelling, which is cached by PDF hash.

Code lives in `backend/src/shortlist/replica/`. The model types are in `DOCUMENT_MODEL.md`.

## Pipeline

```mermaid
flowchart TD
  P[PDF] --> R[pdfread: PageModel]
  R --> T{tiering}
  T -- C --> U[unsupported: template picker]
  T -- A --> XA[adapter.extract]
  T -- B --> XB[generic content + style extraction]
  XB -. ambiguous lines .-> L[LLM role labels, flash + page image]
  L -.-> XB
  XA & XB --> COV{text coverage 100%?}
  COV -- no --> NR1[needs_review: show unplaced lines]
  COV -- yes --> REN[render + compile replica]
  REN --> SC[score vs original]
  SC --> CAL{passed?}
  CAL -- no, budget left --> ADJ[calibrate spacing params] --> REN
  CAL -- yes --> OK[ready]
  CAL -- no, budget spent --> NR2[needs_review: side-by-side + template picker]
```

## 1. Reading the PDF: `PageModel`

Built with `pdfplumber`. Page images come from `pypdfium2`. PyMuPDF is not allowed (AGPL).

| Field | Source |
| --- | --- |
| `pages[].size` | mediabox, in pt |
| `pages[].chars[]` | text, fontname (subset prefix `ABCDEF+` stripped), size, x0/x1/top/bottom, non_stroking_color |
| `pages[].lines[]` | chars grouped by baseline (tolerance 0.5 × median size), then split into **spans** by font, size and colour, and at gaps wider than 1.5 em (left/right columns, right-aligned dates; D-57) |
| `pages[].graphics[]` | pdfplumber `lines` and `rects` (section rules, underlines) |
| `pages[].links[]` | URI link annotations with their rects |
| `pages[].images[]` | image bboxes |
| `meta` | Producer, Creator, page count |

Bold and italic are inferred from the font name (`Bold`, `Semibold`, `BX`, `Italic`, `Oblique`, `TI`), using a lookup table in `replica/fonts.py`.

The kerning/ligature repair is ported from v1 with the F10 fix: only capitals commonly split by kerning (F, L, P, T, V, W, Y), followed by a lowercase continuation that isn't a stop-word. Text alone can't separate a split from real text ("T cells", "Model T engine", "P values"), so in `PageModel` (M1-T6) the join also requires the x-gap between the two glyphs to be below a named fraction of the font's space width (`KERNING_GAP_FRACTION` = 0.7 of the font's measured space, D-57).

## 2. Tiering

Rules are evaluated in order. Thresholds live in `replica/tiering.py` and are calibrated on the corpus in M2.

| Result | Condition |
| --- | --- |
| **C: scanned** | Fewer than 200 text chars on page 1 |
| **C: unreadable glyphs** | Any rotated glyphs or glyphs with no text mapping (`PageModel` `rotated_glyphs`, `unreadable_glyphs`; D-57): their text isn't in the lines, so a replica would drop it. Unmapped glyphs of an icon font (FontAwesome and similar) are decorative: they are counted in `icon_glyphs` and do not trigger this rule, unless they exceed 2% of the page's glyphs, which is C (`ICON_SHARE_MAX`, D-62) |
| **C: too long** | More than 2 pages |
| **C: designed** | Images cover more than 5% of the page area, or **multi-column** (see below) |
| **A** | max over Tier A adapters of `fingerprint(page)` ≥ 0.80 |
| **B** | Otherwise |

**Multi-column test:** cluster the left x of text lines. The page is multi-column if two or more clusters each hold at least 20% of the lines and overlap vertically over at least 30% of the page height. Right-aligned date and location spans are excluded before clustering. Left edges within 12 pt chain into one cluster, and two clusters count as columns only when their left edges are at least 25% of the page width apart, so indented bullets are not a column (D-61).

**Jake's fingerprint features** (weights are tuned in M2; the M1-T7 weights favour structure over fonts, so Jake's template in another bundled font still scores ≥ 0.80, D-58):

- TeX producer (pdfTeX, XeTeX, LuaTeX, xdvipdfmx)
- Computer Modern or Latin Modern fonts
- a centred, small-caps name line
- section headings in small caps, each followed within 6 pt by a horizontal rule at least 90% of the text width
- entries made of a bold left span with a right-aligned span, followed by an italic row
- small `•` bullets indented under entries

## 3. Content extraction

**Tier A:** `adapter.extract(page)` uses the template's known geometry. For Jake's (`adapters/jakes/extract.py`): the first line is the name and the lines before the first heading are contacts; a heading starts at the text's left edge (the body is indented by the list margin); a line led by a bold span starts an entry, a bullet glyph starts a bullet and lines aligned with its text continue it; rows map to fields by the adapter's default `entry_rows`. Every line must land in a node, or extraction raises `NotJakes` and the caller falls back to Tier B.

**Tier B: generic role labelling.**

1. For each line, compute features: size relative to the body median, bold/italic/caps, x offset, alignment (left, centre, right, split left/right), gap above, a rule below, a leading bullet glyph, and date and email/phone/URL patterns.
2. Rules assign a role and a confidence. Roles are `name`, `contact`, `section_heading`, `entry_row`, `bullet`, `bullet_cont`, `paragraph`, `skills_row` and `other`.
3. Lines with confidence below 0.7 are sent **once, in one batch**, to the `extract` model role. The model gets the page PNG plus the numbered line list and returns `{line_id: role}` (prompt `replica_roles`). It never returns text.
4. Assemble the tree:
   - headings open sections, and the section type comes from a heading-synonym table;
   - consecutive `entry_row` lines form an entry. Split left/right spans map to fields by pattern (dates → `dates`, a city/state pattern → `location`, otherwise by row position following `style.entry_rows`). An entry with no bullets whose rows all look the same (bold lead, italic) with nothing on the right is a list, one entry per row (an entry with bullets keeps its rows: a bold title over a bold company is one job); in a `custom` section made only of such one-row entries, each row becomes a `paragraph` that keeps its runs (a certificate line: a bold name, then the issuer) (D-82);
   - a short line right after a row whose right cell ends in a separator in the cell's look (≤ 4 words) is that cell wrapped, not a new entry, when the cell ends in `·`, `•`, `|`, `/` or `&` and holds no date; a link or path (`/repo`, `@handle`, a URL) at the right edge after a gap of 1.5 em (an icon sat there) is the row's right cell; a `Label – text` line goes into the bullet above only when that bullet wrapped onto it (D-83);
   - a mid-gray span (lightness 0.3–0.75, untinted) gets the run colour `subtitle`, unless the page's dominant text colour is itself gray (D-82);
   - `bullet` plus following `bullet_cont` lines merge into one bullet, keeping bold, italic and link runs;
   - skills rows split into `label: items`.
5. Links attach to runs and contacts by bbox overlap.

**Coverage gate:** every non-space character on the page must end up in a node, or be a bullet glyph or separator that the style spec reproduces. Anything uncovered → `needs_review` with the unplaced lines listed. Never drop text silently.

## 4. Style extraction

| StyleSpec field | How it's measured |
| --- | --- |
| `page.size` | mediabox, snapped to letter or a4 within 2 pt |
| `page.margins_pt` | text extents (min x0, max x1, min top, max bottom) across pages |
| `fonts.*` | dominant font per role, mapped through `fonts.yaml` (section 5); sizes are role medians, rounded to 0.5 pt (Jake's `base_size_pt` is the `\normalsize` class size, D-53) |
| `header` | alignment of the name line against the page centre; separator = the non-space glyphs between contacts; 1 or 2 contact lines |
| `heading` | case (all caps, small caps by mixed glyph sizes or an `SC`/`Caps` font name, title case); bold; rule present, weight and position from graphics; space before and after from baselines |
| `entry_rows` | for the first 3 entries: which fields sit left and right on each row, and their bold/italic/size, taking the majority |
| `bullets` | glyph character; indent = glyph x − left margin; `item_sep` = median extra gap between bullet baselines; `bold_keywords` = whether more than 20% of bullets contain a bold run |
| `skills` | label bold?, label suffix, item separator |
| `links` | underline graphics under link rects? colour? does the visible text include `https://`? |
| `spacing` | `line_spread` = median baseline distance ÷ (1.2 × base size); `section_gap` and `entry_gap` = median gaps |
| `colors` | the most common non-black colours per role |

## 5. Fonts

`backend/fonts/fonts.yaml` is the only place font knowledge lives. The schema is D-52 (`docmodel/fonts.py`); abridged:

```yaml
ignore: ["CMSY[0-9]*", "CMMI[0-9]*", "SymbolMT"]   # math/symbol fonts: never mapped or flagged
families:
  - id: carlito
    class: sans
    licence: OFL-1.1
    licence_file: carlito/LICENSE.txt
    package_version: "google/fonts 605c9f2"
    source: "https://github.com/google/fonts/tree/main/ofl/carlito"
    exact: ["Carlito"]
    metric_compatible_with: ["Calibri"]
    files:
      regular: {path: carlito/Carlito-Regular.ttf, sha256: "…"}   # + bold, italic, bolditalic
    smallcaps: {}       # optional: regular / italic small-caps faces (Latin Modern has them)
    optical: {}         # optional per style: [{from_pt, file}], e.g. Latin Modern 10/12/17
```

Patterns are case-sensitive globs matched against the PDF font's base name: the subset tag (`ABCDEF+`) and everything from the first `-` or `,` are removed, so `Arial-BoldMT` → `Arial`. `exact` beats `metric`; weight and width variants (Light, Narrow) are the replica engine's job (M2-T5).

| PDF font (base-name pattern) | Bundled family | Match |
| --- | --- | --- |
| CMR*, CMBX*, CMTI*, CMBXTI*, CMCSC*, LMRoman*, LMRomanCaps*, SFRM*, SFBX*, SFTI*, SFBI*, SFCC*, CMUSerif | Latin Modern Roman | exact (TeX) |
| Calibri | Carlito | metric |
| Cambria | Caladea | metric |
| Arial, ArialMT, Helvetica, Arimo, NimbusSans, NimbusSanL, TeXGyreHeros | Liberation Sans | metric |
| TimesNewRoman*, Times, Tinos, NimbusRomNo9L, NimbusRoman, TeXGyreTermes | Liberation Serif | metric |
| CourierNew*, Courier, Cousine, NimbusMonL, NimbusMonoPS, TeXGyreCursor | Liberation Mono | metric |
| Charter, CharterBT, BitstreamCharter, XCharter | XCharter | exact |
| Lato; SourceSans3 (SourceSansPro: metric) | same | exact |
| Georgia → Gelasio; Roboto, Open Sans, EB Garamond, Fira Sans | not bundled yet (pending O-06) | — |
| anything else | closest bundled font of the same class (serif, sans or mono) | closest, which **is flagged to the user** |

Every font file's licence is checked before commit: OFL or Apache, plus the GUST and Bitstream Charter free licences for Latin Modern and XCharter (D-51). `fonts.yaml` also records each file's sha256, and a test verifies both. The final list is decision O-06.

## 6. Scoring

Both the original and the replica are rasterised at 150 dpi in grayscale.

- **Line alignment:** match lines by normalised text (sequence alignment over the line lists). For each matched pair, compute baseline `dy`, left `dx` and size delta.
- **SSIM:** per page, on images downscaled to 1000 px tall: the same measure as `skimage.metrics.structural_similarity`'s default (uniform 7 x 7 window), computed with numpy (D-67). A page one side lacks is compared with a blank one.

```python
class ReplicaScore(BaseModel):
    tier: Literal["A", "B"]
    lines_matched_pct: float
    lines_within_tol_pct: float   # of ALL the original's lines: matched and |dy| <= tol (A: 1.0 pt, B: 3.0 pt)
    p95_abs_dy_pt: float
    page_count_match: bool
    ssim_min: float
    passed: bool                  # lines_within_tol_pct >= 95 and page_count_match and ssim_min >= T
```

`T` (the SSIM threshold) is set in M2 from the corpus and stored in `backend/evals/baselines/replica_thresholds.yaml`.

## 7. Calibration

- **Tunable parameters** (within StyleSpec bounds): margins, base size (±0.5 pt; for Jake's, the next or previous article class size, D-53), `line_spread`, `item_sep`, `section_gap`, `entry_gap`, heading space before and after.
- **Objective:** mean |dy| over matched lines, plus a large penalty if the page counts differ.
- **Method:** coordinate descent with step halving, at most **8 compiles** per upload. Stop early when the improvement is under 0.2 pt.
- Calibration never changes the content tree.

## 8. Outcomes

| Status | Shown to the user |
| --- | --- |
| `ready` | Nothing extra. They go straight to the JD form |
| `needs_review` | Original and replica side by side with the score, and the buttons "Looks right", "Pick a template" or "Report a problem" |
| `unsupported` | Why (scanned, designed or too long) and the template picker. The extracted content is used if coverage passed; otherwise they're asked for a different file |

The template picker offers every adapter. The generic adapter comes with presets in `adapters/generic/presets/*.yaml`, for example "Classic serif" and "Modern sans".

## Budgets

Ingest should finish in ≤ 20 s at p50. That's PDF read and tiering under 2 s, role labelling (when needed) ~5 s, and up to 9 compiles of a few seconds each. Measure this in M2. If compiles exceed the budget, lower the calibration cap before cutting anything else.
