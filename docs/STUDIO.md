Partly superseded by REVISED.md.

# Web app and studio

The web app has two parts: the **flow** (upload → review → JD → cards → result) and the **studio** (editing a document). It talks only to the API (`API.md`). Types come from `web/src/api/types.gen.ts`, which is generated and never hand-edited.

## Flow screens

| Screen | Shows | Leaves when |
| --- | --- | --- |
| `Upload` | Drop zone (PDF only, ≤ `UPLOAD_MAX_MB`), with a line on what's supported | Upload accepted → `Progress` (ingest) |
| `ReplicaReview` | Original and replica pages side by side at the same zoom, the score in plain words, any substituted fonts, and the buttons **Looks right** / **Pick a template** / **Report a problem** | Accept or pick a template |
| `JdForm` | JD text (required), context text (optional, with examples), and which base version to use | Submit → `Progress` (tailor) |
| `Progress` | Stage list from WebSocket events with real percentages. No fake animation. Once the job description is read, the **ATS match** meter shows the resume's score as it is now (D-85) | Cards pending → `Cards`; done → `Studio`; failed → error with a retry |
| `Cards` | One card at a time, with **Skip** and **Skip all** always visible. A counter "2 of 4". Each card shows its `why`. The keyword picker card (D-88) lists the job's missing terms as checkboxes, none ticked; only ticked ones are sent | All answered or skipped |

For a returning user with a `ready` resume, the app opens on `JdForm`.

## Studio layout

```
┌───────────────┬──────────────────────────────────┬─────────────────┐
│ Changes (n)   │  PDF preview (PDF.js) + overlay  │ Code │ Style    │
│ Suggestions   │  zoom 50–200%, page scroll       │ (tabs)          │
│ Gap note      │                                  │                 │
└───────────────┴──────────────────────────────────┴─────────────────┘
 toolbar: undo · redo · template ▾ · export ▾ · "Use as my base resume"
```

Every screen shares one header (home, **Your resumes**, sign out) with a five-step indicator: Upload → Check replica → Job description → Questions → Studio. It shows progress and doesn't navigate. The studio's toolbar keeps **Undo** and **Redo** on the left and **Download PDF**, its primary action, on the right; both stay in place, disabled, when they can't be used. The side panels are tabs (Changes, Style, Code), each with a line saying what it holds. Below 768px the studio shows one column at a time (**Edit text** / **Preview** / **Review**).

## Visual style

Toned-down neubrutalism (D-89). Tokens are in `web/src/index.css` (`@theme`); shared primitives are in `web/src/flow/ui.tsx` (Button, Card, Badge, Notice, Tabs, Stepper, AppHeader, Page) with their class names in `flow/styles.ts`.

- Cream background, white surfaces, charcoal text and 2px borders, hard offset shadows, 0.5rem radius, system font. No pure black, gradients, blurs or emojis; icons are `lucide-react`.
- Yellow is the one accent (headline marker, current step, selected tab). Coral is the primary action. Green, amber, red and blue only carry meaning, and always with a word or an icon.
- The PDF preview is the user's resume and takes no app styling beyond its frame and the overlays.

## Preview and layout map

- The preview is the compiled PDF rendered with `pdfjs-dist`, with its text layer on.
- Every compile returns a **layout map** in PDF points (origin top-left):

```json
{ "version": 7,
  "pages": [{"w": 612, "h": 792}],
  "nodes": {"s2.e1": [{"p": 0, "x0": 36, "y0": 140.2, "x1": 576, "y1": 212.9}],
            "s2.e1.b3": [{"p": 0, "x0": 48, "y0": 180.1, "x1": 576, "y1": 191.4}]} }
```

- One-line nodes (bullets, paragraphs, skills rows, contacts) get a box around their text; a wrapped one spans the full measure. Blocks (entries, sections, header, raw) run from their first line to the next block across the text width, so they tile with no gaps. Boxes split at page breaks (D-56).
- `Overlay.tsx` scales boxes by the PDF.js viewport scale and draws invisible hit areas. The hover outline shows the node kind. A node can span pages (several boxes).
- A response carrying an older `version` than the one on screen is ignored. Never let a stale compile overwrite a newer preview (this was v1 bug U5).

## Interactions

| Action | Behaviour | API |
| --- | --- | --- |
| **Drag** | `@dnd-kit` drag handle on hover. Drop targets are limited by kind: bullets go within or between entries of any section; entries go within their section or to another section of the same type; sections go anywhere at the top level; header is fixed. The keyboard sensor gives arrow-key moves | `PATCH /documents/{id}` op `move` |
| **Click to edit** | Click a node box → inline editor anchored to the box. Entries get a fields form; bullets and paragraphs get a one-paragraph rich editor (TipTap, MIT) with a toolbar: **B**, *I*, U, link (web, email or phone only; checked here and by the server's `link_scheme`) and the 7-colour palette (`docmodel/palette.py`) plus "default". Enter or leaving the editor saves, Escape cancels; a save that changes nothing sends no op. The read view shows the same marks. The editor and the API exchange `Run`s through pure converters in `web/src/studio/runs.ts` that merge neighbouring runs with the same marks; skills get a chip list. Locked fields show a lock icon, but **the user may edit them**. The rich toolbar also has **Subtitle** (the palette's light gray, `#666666`) | `edit_fields` / `edit_runs` |
| **Entries and sections** | Every entry shows its fields; a "+ field" picker adds a missing one (Title, Subtitle, Organisation, Dates, Location, Link) and emptying a field's box removes it. **⤒** merges an entry into the entry above (its bullets move to the end of that entry's, its text joins the same fields, then it is deleted). Entries, sections, bullets and lines each have a ✕ with a "Delete? Yes / No" confirm. "+ Add entry" (in a section of entries, or an empty one) and "+ Add section" (at the end) open a small form: a heading, what the section holds (entries, bullets or plain lines), the entry parts the user turns on or off, and the first item. Nothing is sent until there is text, and a new section is `custom` | `insert` / `edit_fields` / `move` / `delete` |
| **Style a field** | Every one-line text field (the name, each contact, every section heading, an entry's title/org/dates/location/subtitle, a skills label) is editable, and while its box is open it shows a style bar for the whole field: **B** and *I* cycle through as the template / on / off, U toggles, **Subtitle** sets light gray, and the palette swatches set a colour. Each press sends `edit_fields {styles: {<field>: FieldStyle}}` at once; `{}` returns the field to the template's look. The read view shows the field in its style (D-81) | `edit_fields` |
| **Links** | Each contact has a link field under it (`edit_fields {url}`; an empty box clears it). With no `url` it shows the automatic target the adapters use (email → `mailto:`, a link contact → its text). The preview reads the PDF's own link annotations (pdf.js `getAnnotations`, web/email/phone only) and puts a small ↗ badge at the end of each link that opens it in a new tab, so a click on the linked text still selects the node. The style panel's **Links** control sets plain / underlined / coloured; choosing coloured while the link colour is black also sets the palette blue | `edit_fields` / `set_style` |
| **Hide / delete** | Eye icon hides or shows. A bullet's ✕ asks "Delete? Yes / No" inline, then sends `delete` (Undo brings it back). Hidden nodes stay in the tree, appear greyed in the change list, and can be restored | `hide` / `delete` |
| **Add bullet / numbers** | "+ Add bullet" under an entry's bullets (and under a section's own bullets) opens an empty editor whose placeholder is the generic "Describe an accomplishment"; the `insert` (after the last bullet) is sent only when the user saves some text. A section made of plain lines (paragraphs) gets "+ Add line" the same way, so a new line is a paragraph like its siblings. A • / 1. toggle on an entry or section switches its own bullets between bullets and numbers (`fields.list`) | `insert` / `edit_fields {list}` |
| **Pin** | Context menu. A pinned node is never touched by future tailoring | `pin` |
| **Code pane** | CodeMirror 6 with a LaTeX mode (`@codemirror/legacy-modes` stex). It shows the adapter's generated `.tex`, scrolls to the selected node's lines (from `line_map`), and edits are sent 800 ms after typing stops. Parse errors underline the line and the document doesn't change | `PUT /documents/{id}/latex` |
| **Style panel** | Controls map 1:1 to `StyleSpec` fields: font family (from `fonts.yaml`), base/name/heading size, margins, line spread, section/entry gap, heading case and rule, bullet glyph and spacing, link style, sliders for the space between sections, under headings, between entries and between bullets (0 removes it), heading colour (also its rule) and text colour from black plus the 7-colour palette (D-79 widens REVISED.md §7 here). Changes go to the server 300 ms after the last one | `PATCH` op `set_style` |
| **Template** | Picker with thumbnails. Switching keeps the content tree | `set_adapter` |
| **Change list** | Grouped by section. Each item shows the op, before → after, the `reason`, and its cites (hovering shows the fact quote and source). **Accept** / **Reject** per change, plus **Accept all**. Clicking an item highlights it on the preview | `accept_change` / `reject_change` |
| **Suggestions** | `suggest` ops, such as moving Projects above Experience, with an **Apply** button | `move` |
| **ATS match** | The run's before → after score (D-85, computed in code from the visible text and the job's own wording), must/nice keyword counts, and every job keyword marked found ✓, another spelling ≈ or missing ✗, with the ones tailoring added flagged. The after-score is rescored in the browser on the current document with the same formula (`studio/liveScore.ts`; another-spelling matches keep the server's half credit, sections/contact keep the server's parse score), so the user's edits move it. Below it, **Job title** shows the posting's title and the headline, and lets the user set or add the headline (an `edit_fields`/`insert` studio op; D-88) | — |
| **Keyword highlights** | A header toggle (on by default) highlights, on the preview, every job keyword the tailored version shows: green where tailoring added it, yellow where the original already had it. Hovering names the requirement. Positions come from the PDF's text runs | — |
| **Gap note** | Must, nice and skipped lists with suggestions. Downloadable as `.md` | — |
| **Undo / redo** | Moves between document versions | `POST /documents/{id}/revert` |
| **Export** | PDF, `.tex`, Overleaf zip (`.tex` + fonts + a README). Pending changes count as accepted | `GET /documents/{id}/export` |

While a compile is running, the current preview stays visible with an "Updating…" chip. Mutations are queued client-side and sent in order. Each response carries the new version number.

## State

- **Server cache:** TanStack Query, keyed by document id + version.
- **Studio UI state:** Zustand (selection, open panels, pending mutation queue).
- **One WebSocket per open run or document** for progress and compile results. It reconnects with backoff and replays missed events (`API.md`).

## Accessibility

- Every drag action has a keyboard path.
- Card answers can be given with the keyboard alone.
- Keyboard focus shows a 2px ring everywhere; the panel tabs move with the arrow keys.
- Yes and No on a card look the same, so the screen never nudges the user into a claim.
- Contrast follows WCAG AA.
- The preview overlay exposes node labels to screen readers ("Bullet 3 in Software Engineer, Acme").


## Running it locally

```
make db-up db-migrate      # Postgres
make api                   # :8000
make worker                # ingest + tailor jobs (needs DEEPSEEK_API_KEY for tailoring)
make compiler              # LaTeX compiles
make dev-token             # prints a sign-in token; paste it into the app
make web                   # :5173, proxies /v1 to the API
```
