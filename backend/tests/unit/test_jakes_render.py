"""Jake's adapter render (M1-T3): golden, markers, determinism, R4/R5, style fields, escaping."""

import copy
import warnings
from pathlib import Path
from typing import Any

import pytest

from shortlist.adapters.base import UnsupportedStyle, line_map
from shortlist.adapters.jakes.render import SUPPORTED_FIELDS, JakesAdapter
from shortlist.docmodel.models import ContentTree, StyleSpec
from shortlist.docmodel.tree import walk
from tests import jakes_sample

GOLDEN = Path(__file__).resolve().parents[1] / "golden" / "jakes" / "canonical.tex"
ADAPTER = JakesAdapter()


def render(tree: dict[str, Any] | None = None, style: dict[str, Any] | None = None) -> str:
    t = ContentTree.model_validate(tree or jakes_sample.tree_data())
    s = StyleSpec.model_validate(style or jakes_sample.style_data())
    return ADAPTER.render(t, s).tex


def test_golden(update_golden: bool) -> None:
    tex = render()
    if update_golden:
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(tex, encoding="utf-8", newline="\n")
    assert tex == GOLDEN.read_text(encoding="utf-8"), "golden changed: rerun with --update-golden"


def test_same_input_same_bytes() -> None:
    assert render() == render()


def test_every_visible_node_has_a_marker() -> None:
    tree = jakes_sample.tree()
    result = ADAPTER.render(tree, jakes_sample.style())
    expected = {n.id for n in walk(tree.root) if n.kind != "document"}
    assert set(result.line_map) == expected
    lines = result.tex.splitlines()
    for node in walk(tree.root):
        if node.kind in ("bullet", "skills_row", "contact", "paragraph"):
            first, last = result.line_map[node.id]
            assert first == last
            assert lines[first - 1].endswith(f"%@n:{node.id}")


def test_hidden_nodes_are_not_rendered_at_all() -> None:
    data = jakes_sample.tree_data()
    exp = data["root"]["children"][2]
    exp["children"][0]["children"][0]["hidden"] = True  # a bullet
    exp["children"][1]["hidden"] = True  # an entry
    data["root"]["children"][0]["children"][3]["hidden"] = True  # a contact
    tex = render(data)
    assert "s2.e1.b1" not in tex
    assert "store data from learning" not in tex
    assert "s2.e2" not in tex
    assert "Information Technology Support" not in tex
    assert "%@n:c4" not in tex
    assert "{github.com/jake}" not in tex


def test_line_map_rejects_broken_markers() -> None:
    with pytest.raises(ValueError, match="unclosed"):
        line_map("%@begin:s1\nx")
    with pytest.raises(ValueError, match="repeats"):
        line_map("a %@n:b1\nb %@n:b1")


# --------------------------------------------------------------------------- v1 bugs R4, R5


def test_r4_missing_email_prints_no_empty_mailto_and_separators_adapt() -> None:
    data = jakes_sample.tree_data()
    contacts = data["root"]["children"][0]["children"]
    del contacts[1]  # the email
    tex = render(data)
    assert "mailto:" not in tex
    header = tex[tex.index("%@begin:header") : tex.index("%@end:header")]
    assert header.count("$|$") == 2  # three contacts, two separators
    assert "    123-456-7890 %@n:c1" in header  # the first contact has no leading separator


def test_r4_project_without_tech_or_dates_has_no_dangling_separator() -> None:
    data = jakes_sample.tree_data()
    project = data["root"]["children"][3]["children"][0]
    del project["items"]
    del project["fields"]["dates"]
    tex = render(data)
    assert r"\resumeProjectHeading{\textbf{Gitlytics}}{}" in tex


def test_r5_template_loads_cleanly_with_warnings_as_errors() -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        fresh = JakesAdapter()
        fresh.render(jakes_sample.tree(), jakes_sample.style())


# --------------------------------------------------------------------------- style fields


def _set(data: dict[str, Any], dotted: str, value: Any) -> None:
    target = data
    *path, last = dotted.split(".")
    for key in path:
        target = target.setdefault(key, {})
    target[last] = value


CHANGES: dict[str, Any] = {
    "page.size": "a4",
    "page.margins_pt.top": 50,
    "page.margins_pt.bottom": 50,
    "page.margins_pt.left": 50,
    "page.margins_pt.right": 50,
    "fonts.body.family": "xcharter",
    "fonts.heading.family": "xcharter",  # has small caps
    "fonts.name.family": "lato",
    "fonts.base_size_pt": 12,
    "fonts.name_size_pt": 20,
    "fonts.heading_size_pt": 13,
    "colors.text": "#111111",
    "colors.heading": "#222222",
    "colors.rule": "#333333",
    "colors.link": "#444444",
    "header.align": "left",
    "header.name_bold": False,
    "header.name_smallcaps": True,
    "header.contact_separator": " / ",
    "header.contact_lines": 2,
    "heading.case": "upper",
    "heading.bold": True,
    "heading.rule": "none",
    "heading.rule_weight_pt": 1,
    "bullets.glyph": chr(0x2013),
    "skills.label_bold": False,
    "skills.label_suffix": " -",
    "skills.separator": " | ",
    "links.style": "plain",
    "spacing.line_spread": 1.1,
}


# Latin Modern has no bold small caps, so these changes are tested with small caps off.
CONTEXT: dict[str, dict[str, Any]] = {
    "heading.bold": {"heading.case": "upper"},
    "header.name_smallcaps": {"header.name_bold": False},
}


def test_every_supported_field_has_a_change_case() -> None:
    assert set(CHANGES) == set(SUPPORTED_FIELDS)


@pytest.mark.parametrize("field", SUPPORTED_FIELDS)
def test_every_supported_style_field_changes_the_output(field: str) -> None:
    base = copy.deepcopy(jakes_sample.style_data())
    for other, value in CONTEXT.get(field, {}).items():  # settings the change needs
        _set(base, other, value)
    style = copy.deepcopy(base)
    _set(style, field, CHANGES[field])
    assert render(style=style) != render(style=base), f"{field} had no effect"


def test_only_class_base_sizes_are_supported() -> None:
    style = jakes_sample.style_data()
    style["fonts"]["base_size_pt"] = 9
    with pytest.raises(UnsupportedStyle, match="base sizes"):
        render(style=style)


def test_a_style_for_another_adapter_is_refused() -> None:
    style = jakes_sample.style_data()
    style["adapter"] = "generic"
    with pytest.raises(UnsupportedStyle):
        render(style=style)


# --------------------------------------------------------------------------- escaping, links, raw


def test_text_is_escaped_and_links_are_targets() -> None:
    data = jakes_sample.tree_data()
    bullet = data["root"]["children"][2]["children"][0]["children"][0]
    bullet["runs"] = [{"text": r"50% of $5 & #1 a_b {x} ~ ^ \ end"},
                      {"text": " docs", "url": "https://x.com/a_b"}]  # fmt: skip
    contacts = data["root"]["children"][0]["children"]
    contacts[2]["fields"]["url"] = "javascript:alert(1)"  # D-39: not linked
    tex = render(data)
    assert (
        r"50\% of \$5 \& \#1 a\_b \{x\} \textasciitilde{} \textasciicircum{} \textbackslash{} end"
        in tex
    )
    assert r"\href{https://x.com/a\_b}{\underline{ docs}}" in tex
    assert "javascript" not in tex
    assert r"$|$ linkedin.com/in/jake %@n:c3" in tex


def test_identity_text_disables_tex_ligatures() -> None:
    assert "Ligatures=TeXOff" in render()


def test_raw_nodes_are_kept_verbatim_with_markers() -> None:
    data = jakes_sample.tree_data()
    data["root"]["children"][2]["children"][0]["children"].append(
        {"id": "x1", "kind": "raw", "latex": r"\item\small{Hand-written \LaTeX}"}
    )
    tex = render(data)
    assert "%@begin:x1\n" + r"\item\small{Hand-written \LaTeX}" + "\n%@end:x1" in tex


def test_summary_paragraph_and_section_level_bullets_render() -> None:
    data = jakes_sample.tree_data()
    data["root"]["children"].insert(1, {
        "id": "s9", "kind": "section", "fields": {"title": "Summary", "type": "summary"},
        "children": [{"id": "s9.p1", "kind": "paragraph", "runs": [{"text": "Backend engineer."}]}],
    })  # fmt: skip
    data["root"]["children"].append({
        "id": "s8", "kind": "section", "fields": {"title": "Volunteering", "type": "custom"},
        "children": [{"id": "s8.b1", "kind": "bullet", "runs": [{"text": "Ran a club"}]}],
    })  # fmt: skip
    tex = render(data)
    assert r"\small{\item{Backend engineer.}} %@n:s9.p1" in tex
    assert r"\resumeItem{Ran a club} %@n:s8.b1" in tex
