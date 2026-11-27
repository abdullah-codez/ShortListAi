"""Bundled fonts in Tectonic through fontspec: styles, small caps, optical sizes (M1-T2, D-52)."""

import pytest

from shortlist.adapters.fontspec import font_declaration
from shortlist.compile.tectonic import CompileFailed, compile_tex
from shortlist.docmodel.fonts import catalogue
from tests.pdfprobe import font_names

pytestmark = pytest.mark.integration

# The PostScript name every embedded face of a family starts with.
PS_PREFIX = {
    "latin-modern-roman": "LMRoman10-",
    "xcharter": "XCharter-",
    "carlito": "Carlito",
    "caladea": "Caladea",
    "lato": "Lato-",
    "liberation-sans": "LiberationSans",
    "liberation-serif": "LiberationSerif",
    "liberation-mono": "LiberationMono",
    "source-sans-3": "SourceSans3-",
}


def _doc(family_id: str, body: str) -> str:
    return "\n".join(
        [
            r"\documentclass[11pt]{article}",
            r"\usepackage{fontspec}",
            font_declaration(catalogue().get(family_id)),
            r"\begin{document}",
            body,
            r"\end{document}",
            "",
        ]
    )


def _compile(family_id: str, body: str, tectonic: str) -> set[str]:
    family = catalogue().get(family_id)
    out = compile_tex(
        _doc(family_id, body), tectonic=tectonic, timeout_s=180, assets=family.assets()
    )
    return font_names(out.pdf)


def test_every_family_has_a_ps_prefix() -> None:
    assert set(PS_PREFIX) == {f.id for f in catalogue().families}


@pytest.mark.parametrize("family_id", sorted(PS_PREFIX))
def test_family_compiles_with_all_four_styles(tectonic_bin: str, family_id: str) -> None:
    names = _compile(
        family_id, r"Regular \textbf{Bold} \textit{Italic} \textbf{\textit{Both}}", tectonic_bin
    )
    assert len(names) == 4, names  # each style is its own file
    assert all(n.startswith(PS_PREFIX[family_id]) for n in names), names


def test_fonts_come_only_from_the_job_directory(tectonic_bin: str) -> None:
    with pytest.raises(CompileFailed):  # no assets: nothing to find, no silent system fallback
        compile_tex(_doc("lato", "x"), tectonic=tectonic_bin, timeout_s=180)


def test_latin_modern_small_caps_and_optical_sizes(tectonic_bin: str) -> None:
    body = "\n".join(
        [
            r"{\scshape Small Caps} {\itshape\scshape Italic Caps}",
            r"{\large Large} {\large\bfseries Large Bold} {\large\itshape Large Italic}",
            r"{\Huge Huge} {\Huge\bfseries Huge Bold}",
        ]
    )
    names = _compile("latin-modern-roman", body, tectonic_bin)
    assert {
        "LMRomanCaps10-Regular",
        "LMRomanCaps10-Oblique",
        "LMRoman12-Regular",
        "LMRoman12-Bold",
        "LMRoman12-Italic",
        "LMRoman17-Regular",
    } <= names, names


@pytest.mark.parametrize(
    "body", [r"{\scshape Caps}", r"{\large\scshape Heading Caps}", r"{\Huge\scshape Name Caps}"]
)
def test_small_caps_survive_every_size_switch(tectonic_bin: str, body: str) -> None:
    # Separate compiles: a size switch must not swap the caps font for an upright optical size.
    names = _compile("latin-modern-roman", body, tectonic_bin)
    assert "LMRomanCaps10-Regular" in names, names
    # (LMRoman10-Regular is the page number.) No upright optical size took the caps' place:
    assert not {n for n in names if n.startswith(("LMRoman12", "LMRoman17"))}, names
