"""Jake's adapter: fixes from the M1-T3 fidelity review (D-53)."""

import copy
from typing import Any

import pytest
from pydantic import ValidationError

from shortlist.adapters.base import UnsupportedStyle, line_map
from shortlist.adapters.jakes.params import JakesParams
from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.docmodel.models import ContentTree, Node, StyleSpec
from tests import jakes_sample

ADAPTER = JakesAdapter()


def render(tree: dict[str, Any] | None = None, style: dict[str, Any] | None = None) -> str:
    t = ContentTree.model_validate(tree or jakes_sample.tree_data())
    s = StyleSpec.model_validate(style or jakes_sample.style_data())
    return ADAPTER.render(t, s).tex


def _style(**sections: dict[str, Any]) -> dict[str, Any]:
    style = copy.deepcopy(jakes_sample.style_data())
    for key, value in sections.items():
        style[key] = {**style.get(key, {}), **value}
    return style


@pytest.mark.parametrize(
    ("sections", "message"),
    [
        (
            {"fonts": {"heading": {"family": "lato", "match": "chosen"}}},
            "Lato has no regular small caps",
        ),
        ({"heading": {"case": "smallcaps", "bold": True}}, "no bold small caps for the heading"),
        (
            {"header": {"name_smallcaps": True, "name_bold": True}},
            "no bold small caps for the name",
        ),
        ({"fonts": {"body": {"family": "comic-sans", "match": "chosen"}}}, "isn't bundled"),
    ],
)
def test_styles_the_fonts_cant_produce_are_refused(sections: dict[str, Any], message: str) -> None:
    with pytest.raises(UnsupportedStyle, match=message):
        render(style=_style(**sections))


def test_small_caps_are_allowed_where_the_font_has_them() -> None:
    xcharter = {"family": "xcharter", "match": "chosen"}
    style = _style(
        fonts={"heading": xcharter, "name": xcharter},
        heading={"bold": True},
        header={"name_smallcaps": True},
    )
    assert r"\scshape" in render(style=style)


def test_entry_fields_outside_the_rows_are_still_printed() -> None:
    data = jakes_sample.tree_data()
    data["root"]["children"][1]["children"][0]["fields"]["subtitle"] = "GPA 3.9"
    data["root"]["children"][2]["children"][0]["items"] = ["FastAPI", "PostgreSQL"]
    project = data["root"]["children"][3]["children"][0]
    project["fields"].update(org="Open Source", url="https://x.com/gitlytics")
    tex = render(data)
    assert r"\resumeSubSubheading{GPA 3.9}{}" in tex
    assert r"\resumeSubSubheading{FastAPI, PostgreSQL}{}" in tex
    assert r"\resumeSubSubheading{Open Source}{}" in tex  # the url went on the slotted title
    assert r"\href{https://x.com/gitlytics}{\underline{Gitlytics}}" in tex


def test_a_url_on_an_empty_title_is_still_printed() -> None:
    data = jakes_sample.tree_data()
    project = data["root"]["children"][3]["children"][0]
    project["fields"].update(title="", url="https://x.com/gitlytics")
    assert r"\href{https://x.com/gitlytics}{\underline{x.com/gitlytics}}" in render(data)


def test_comma_separators_get_no_stray_space() -> None:
    style = _style(header={"contact_separator": ", "})
    style["adapter_params"] = {
        "entry_rows": {
            "experience": [
                {"left": {"fields": ["org", "location"], "separator": ", "},
                 "right": {"fields": ["dates"]}},
            ]
        }
    }  # fmt: skip
    tex = render(style=style)
    assert r"Texas A\&M University, College Station, TX" in tex
    assert "    123-456-7890%@n:c1" in tex  # no space before the comma
    assert r"    ,\href{mailto:x@x.com}" not in tex
    assert "123-456-7890 ," not in tex


def test_pipe_separators_keep_their_spaces() -> None:
    tex = render()
    assert "    123-456-7890 %@n:c1" in tex
    assert r"    $|$ \href{mailto:x@x.com}" in tex


def test_blank_contacts_print_nothing() -> None:
    data = jakes_sample.tree_data()
    data["root"]["children"][0]["children"][1]["fields"]["text"] = "   "
    tex = render(data)
    header = tex[tex.index("%@begin:header") : tex.index("%@end:header")]
    assert "%@n:c2" not in header
    assert header.count("$|$") == 2
    assert "underline{}" not in header


def test_header_raw_children_keep_their_place() -> None:
    data = jakes_sample.tree_data()
    data["root"]["children"][0]["children"].insert(1, {"id": "x1", "kind": "raw", "latex": "x"})
    tex = render(data)
    assert tex.index("%@n:c1") < tex.index("%@begin:x1") < tex.index("%@n:c2")


def test_project_layouts_have_one_row() -> None:
    two = [{"left": {"fields": ["title"]}}, {"left": {"fields": ["org"]}}]
    with pytest.raises(ValidationError, match="exactly one row"):
        JakesParams.model_validate({"entry_rows": {"projects": two}})


def test_line_map_counts_only_newlines() -> None:
    assert line_map("a" + chr(0x0C) + "b\nc %@n:x") == {"x": (2, 2)}


@pytest.mark.parametrize(
    "latex",
    ["foo %@n:ghost", "%@end:s2.e1", "a" + chr(0x0C) + "b", "a" + chr(0x2028) + "b", "a\r\nb"],
)
def test_raw_latex_cant_spoof_markers_or_hide_line_breaks(latex: str) -> None:
    with pytest.raises(ValidationError):
        Node.model_validate({"id": "x", "kind": "raw", "latex": latex})
    style = jakes_sample.style_data()
    style["raw_preamble"] = latex
    with pytest.raises(ValidationError):
        StyleSpec.model_validate(style)


def test_empty_skills_label_has_no_leading_colon() -> None:
    data = jakes_sample.tree_data()
    data["root"]["children"][4]["children"][0]["fields"] = {}
    tex = render(data)
    assert "     {Java, Python, C/C++" in tex
    assert r"\textbf{}" not in tex


def test_lost_glyphs_stop_the_compile() -> None:
    assert r"\tracinglostchars=3" in render()


def test_the_adapter_declares_its_tier() -> None:
    assert ADAPTER.tier == "A"
