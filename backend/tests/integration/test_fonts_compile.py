"""Every bundled family loads in Tectonic through fontspec, with its four styles (M1-T2)."""

import pytest

from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.fonts import STYLES, catalogue
from tests.pdfprobe import font_names

pytestmark = pytest.mark.integration


def _doc(names: dict[str, str]) -> str:
    font = (
        r"\setmainfont{" + names["regular"] + r"}[Path=./fonts/, BoldFont=" + names["bold"]
        + r", ItalicFont=" + names["italic"] + r", BoldItalicFont=" + names["bolditalic"] + "]"
    )  # fmt: skip
    return "\n".join(
        [
            r"\documentclass{article}",
            r"\usepackage{fontspec}",
            font,
            r"\begin{document}",
            r"Regular \textbf{Bold} \textit{Italic} \textbf{\textit{Both}}",
            r"\end{document}",
            "",
        ]
    )


@pytest.mark.parametrize("family_id", [f.id for f in catalogue().families])
def test_family_compiles_with_all_four_styles(tectonic_bin: str, family_id: str) -> None:
    family = catalogue().get(family_id)
    names: dict[str, str] = {s: family.files[s].path.split("/")[-1] for s in STYLES}
    assets = {f"fonts/{names[s]}": family.path(s) for s in STYLES}
    out = compile_tex(_doc(names), tectonic=tectonic_bin, timeout_s=180, assets=assets)
    assert len(font_names(out.pdf)) == 4, font_names(out.pdf)  # each style is its own file


@pytest.mark.parametrize("bad", ["../x.ttf", "/abs.ttf", "main.tex", "a\\b.ttf"])
def test_assets_must_stay_inside_the_job(tectonic_bin: str, bad: str) -> None:
    source = catalogue().get("lato").path("regular")
    with pytest.raises(ValueError, match="relative path inside the job"):
        compile_tex("x", tectonic=tectonic_bin, timeout_s=10, assets={bad: source})
