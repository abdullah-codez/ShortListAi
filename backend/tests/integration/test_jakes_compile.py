"""Jake's adapter through Tectonic (M1-T3): the canonical sample matches the original template,
identity text survives, and style variants compile."""

import copy
from pathlib import Path
from typing import Any

import pytest

from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.compile.pages import page_text, render_pages
from shortlist.compile.tectonic import compile_tex
from shortlist.docmodel.models import ContentTree, StyleSpec
from tests import jakes_sample
from tests.pdfprobe import font_names
from tests.visual import ssim

pytestmark = pytest.mark.integration

ORIGINAL = Path(__file__).resolve().parents[1] / "fixtures" / "jakes_original" / "resume.tex"
# pdfTeX-only primitives the original uses, made harmless for XeTeX (D-53).
XETEX_SHIM = (
    r"\ifdefined\pdfgentounicode\else\newcount\pdfgentounicode\fi" + "\n"
    + r"\ifdefined\pdfglyphtounicode\else\def\pdfglyphtounicode#1#2{}\fi" + "\n"
)  # fmt: skip
# ROADMAP.md M1-T3 asks for >= 0.99. The measured result is pixel-identical, so the test holds
# it to 0.999 (one changed date scores 0.9998) and compares the extracted text exactly.
SSIM_GATE = 0.999
ADAPTER = JakesAdapter()


def _compile(tree: dict[str, Any], style: dict[str, Any], tectonic: str) -> bytes:
    t, s = ContentTree.model_validate(tree), StyleSpec.model_validate(style)
    out = compile_tex(
        ADAPTER.render(t, s).tex, tectonic=tectonic, timeout_s=300, assets=ADAPTER.assets(s)
    )
    return out.pdf


def _original(tectonic: str) -> bytes:
    src = ORIGINAL.read_text(encoding="utf-8")
    head = r"\documentclass[letterpaper,11pt]{article}" + "\n"
    assert head in src
    return compile_tex(
        src.replace(head, head + XETEX_SHIM, 1), tectonic=tectonic, timeout_s=300
    ).pdf


def test_canonical_sample_matches_the_original_template(tectonic_bin: str) -> None:
    ours = _compile(jakes_sample.tree_data(), jakes_sample.style_data(), tectonic_bin)
    original = _original(tectonic_bin)
    assert font_names(ours) == font_names(original)
    a, b = render_pages(ours), render_pages(original)
    assert len(a) == len(b) == 1
    assert ssim(a[0], b[0]) >= SSIM_GATE
    assert " ".join(page_text(ours)[0].split()) == " ".join(page_text(original)[0].split())


def test_identity_text_prints_as_typed(tectonic_bin: str) -> None:
    data = jakes_sample.tree_data()
    data["root"]["children"][0]["fields"]["name"] = "Sean O'Brien"
    entry = data["root"]["children"][1]["children"][0]
    entry["fields"]["dates"] = "2018--2021"
    entry["fields"]["org"] = "``Quoted'' University"
    text = page_text(_compile(data, jakes_sample.style_data(), tectonic_bin))[0]
    assert "O'Brien" in text  # not a typographic apostrophe
    assert "2018--2021" in text  # not an en dash
    assert "``Quoted'' University" in text


@pytest.mark.parametrize(
    "changes",
    [
        {"page": {"size": "a4", "margins_pt": {"top": 54, "bottom": 54, "left": 50, "right": 50}},
         "header": {"align": "left", "name_bold": False, "name_smallcaps": False,
                    "contact_separator": " / ", "contact_lines": 2},
         "heading": {"case": "upper", "bold": True, "rule": "above", "rule_weight_pt": 1},
         "bullets": {"glyph": chr(0x25AA)}, "links": {"style": "colored"},
         "colors": {"text": "#222222", "heading": "#003366", "rule": "#003366", "link": "#0055AA"}},
        {"fonts": {"body": {"family": "xcharter", "match": "exact"},
                   "heading": {"family": "lato", "match": "chosen"},
                   "name": {"family": "source-sans-3", "match": "chosen"},
                   "base_size_pt": 10, "name_size_pt": 20, "heading_size_pt": 12},
         "skills": {"label_bold": False, "label_suffix": " -", "separator": " | "},
         "spacing": {"line_spread": 1.05}, "bullets": {"glyph": "none"},
         "heading": {"case": "as_is"}},  # Lato has no small caps
    ],
)  # fmt: skip
def test_style_variants_compile(tectonic_bin: str, changes: dict[str, Any]) -> None:
    style = copy.deepcopy(jakes_sample.style_data())
    for key, value in changes.items():
        style[key] = {**style.get(key, {}), **value} if isinstance(value, dict) else value
    pdf = _compile(jakes_sample.tree_data(), style, tectonic_bin)
    assert pdf.startswith(b"%PDF")


def test_a_character_the_font_lacks_stops_the_compile(tectonic_bin: str) -> None:
    from shortlist.compile.tectonic import CompileFailed

    data = jakes_sample.tree_data()
    bullet = data["root"]["children"][2]["children"][0]["children"][0]
    bullet["runs"] = [{"text": "Built " + chr(0x4E2D) + chr(0x6587) + " search"}]  # CJK
    with pytest.raises(CompileFailed):
        _compile(data, jakes_sample.style_data(), tectonic_bin)
