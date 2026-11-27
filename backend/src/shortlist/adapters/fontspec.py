"""fontspec declarations for bundled font families (DOCUMENT_MODEL.md rendering contract §5).

Fonts are loaded only from the job directory (`fonts/<family id>/`, copied there as the family's
`assets()`), by file name, never by system lookup. Optical sizes and small caps come from the
catalogue (D-52), so `\\scshape` and large sizes use the real designs instead of a scaled or
faked shape.
"""

from shortlist.docmodel.fonts import ASSET_DIR, FontFamily, OpticalSize, Style


def _name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def _sizes(sizes: tuple[OpticalSize, ...]) -> str:
    parts = []
    for i, size in enumerate(sizes):
        lo = "" if size.from_pt == 0 else f"{size.from_pt:g}"
        hi = f"{sizes[i + 1].from_pt:g}" if i + 1 < len(sizes) else ""
        parts.append("{Size=" + lo + "-" + hi + ",Font=" + _name(size.file.path) + "}")
    return "SizeFeatures={" + ",".join(parts) + "}"


_FEATURE_KEY: dict[Style, str] = {
    "regular": "UprightFeatures",
    "bold": "BoldFeatures",
    "italic": "ItalicFeatures",
    "bolditalic": "BoldItalicFeatures",
}


def font_declaration(
    family: FontFamily, command: str = "setmainfont", extra: tuple[str, ...] = ()
) -> str:
    """One `\\setmainfont{...}[...]` line (or another fontspec command) for `family`."""
    files = family.files
    options = [
        f"Path=./{ASSET_DIR}/{family.id}/",
        f"BoldFont={_name(files['bold'].path)}",
        f"ItalicFont={_name(files['italic'].path)}",
        f"BoldItalicFont={_name(files['bolditalic'].path)}",
    ]
    features: dict[Style, list[str]] = {style: [] for style in _FEATURE_KEY}
    for style, sizes in family.optical.items():
        features[style].append(_sizes(sizes))
    if "regular" in family.smallcaps:
        features["regular"].append(f"SmallCapsFont={_name(family.smallcaps['regular'].path)}")
    if "italic" in family.smallcaps:
        features["italic"].append(f"SmallCapsFont={_name(family.smallcaps['italic'].path)}")
    for style, items in features.items():
        if items:
            options.append(f"{_FEATURE_KEY[style]}={{{','.join(items)}}}")
    options.extend(extra)
    return "\\" + command + "{" + _name(files["regular"].path) + "}[" + ",".join(options) + "]"
