# Known limits

Exotic edge cases we know about and have decided not to fix or test (REVISED.md §10). One line each; add a line, don't add a fix.

- Scorer (`replica/score.py`): zero-size page images raise `ZeroDivisionError`; a replica on a different page size is stretched to the original's before scoring; SSIM uses population covariance (skimage's default uses the sample covariance, about 2% different).
- Icon fonts that carry a text mapping arrive as private-use characters and fail the coverage gate (`needs_review`); unmapped icon glyphs are dropped with a note.
- Style extraction: per-section entry looks that differ from the lead section's are drawn alike; rule colour is the heading colour (PDF graphics carry no stroke colour).
- Fonts: SemiBold, Demi, Extra and Ultra weights map to the nearest regular or bold face.
- Template picker: generic presets only; Tier C (scanned, multi-column, designed, over 2 pages) is `unsupported` with no document, so it has no picker yet.
- A character the bundled font lacks (a Greek letter in Latin Modern, for example) stops the compile (D-53): the resume goes to `needs_review` as "couldn't be built". No glyph fallback yet.
- Superscripts (`R²`, footnote marks) become plain text next to their word (`R2`); only 1, 2 and 3 could be drawn raised in every font, so no superscript is reproduced yet.
- Icons (GitHub, LinkedIn, phone marks) are dropped, not redrawn.
- `canon.supports` still matches an ordinary-word skill outside the denylist in any prose case (O-12: "Fluent in Spanish" shows Fluent); a card settles it when it matters.
- JD `years` and `priority` are the model's reading of the posting; only `terms` are checked against it.
- Write checks: a number written as a word ("3 million") can match a bare "3" in a fact (only the support check catches it); rounding down applies to every number, so "10 engineers" may become "9"; a technology outside the canonical, posting and fact vocabulary, or a new employer or school, is checked only by the support check.
- Fit: a hide can take an AI-added bullet; a tightened bullet that fails to apply reverts that bullet to the user's text.
- Card notes: a note that names the skill but is weak evidence ("only read about it", "did a tutorial") counts as a yes (skills row only); a denial worded in a way the lexicon doesn't know could pass.
- Studio formatting: an AI rewrite of a bullet (`rewrite_bullet`) drops that bullet's marks, colour and links (rejecting the change restores them); the replica engine doesn't detect numbered lists, underlines or coloured runs in the uploaded PDF; long underlined links don't break across lines; when the link style underlines, a run's own underline on a link is lost on a code-pane reparse (same output); the code pane can't switch a list between bullets and numbers; `list` on a section that holds only entries does nothing. Field styles: the same goes for a linked field's own underline (a contact or an entry title with a url); the replica engine reads no field style from the PDF (gray text in bullets and paragraphs does become Subtitle, D-82, but a gray entry field starts unstyled; every mid gray, light or dark, becomes the one Subtitle gray #666666); with heading case upper or title, a code-pane edit of a heading (text or style) stores the heading in that case.
- Row layout (D-83): a justified body line ending in a link after a stretched gap of 1.5 em or more can be read as an entry row; switching to the generic adapter in the studio keeps only rows the base set explicitly (Jake's built-in defaults are kept by the template picker, not by `set_adapter`); deleting an entry's row line in the code pane keeps that row's fields from before.
