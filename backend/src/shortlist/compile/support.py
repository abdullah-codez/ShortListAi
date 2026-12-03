"""Static LaTeX support files every compile job gets (the layout marks, the generic class)."""

from pathlib import Path

from shortlist.compile.layout import MARKS_ASSET, MARKS_STY

GENERIC_CLS = Path(__file__).with_name("shortlist-generic.cls")
GENERIC_ASSET = "shortlist-generic.cls"

SUPPORT_ASSETS: dict[str, Path] = {MARKS_ASSET: MARKS_STY, GENERIC_ASSET: GENERIC_CLS}
