"""The generic adapter (M2-T2, D-63): rendering contract, every supported style field, presets,
and the code-pane round trip through the shared parser."""

import copy
import uuid
from pathlib import Path
from typing import Any

import pytest

from shortlist.adapters.base import UnsupportedStyle
from shortlist.adapters.generic.presets import presets
from shortlist.adapters.generic.render import SUPPORTED_FIELDS, GenericAdapter
from shortlist.adapters.jakes.parse import TexParseError
from shortlist.compile.layout import MARKS_ASSET
from shortlist.compile.support import SUPPORT_ASSETS
from shortlist.docmodel.models import ContentTree, DocumentVersion, StyleSpec
from shortlist.docmodel.tree import walk
from tests import jakes_sample
from tests.integration.test_layout_map import document

ADAPTER = GenericAdapter()
CLASSIC = "classic_serif"


def style_data(preset: str = CLASSIC) -> dict[str, Any]:
    return presets()[preset].style.model_dump(mode="json", exclude_none=True)


def render(tree: dict[str, Any] | None = None, style: dict[str, Any] | None = None) -> str:
    t = ContentTree.model_validate(tree or jakes_sample.tree_data())
    s = StyleSpec.model_validate(style or style_data())
    return ADAPTER.render(t, s).tex


def version(tree: dict[str, Any] | None = None, style: dict[str, Any] | None = None) -> Any:
    return DocumentVersion(
        document_id=uuid.uuid4(), resume_id=uuid.uuid4(), kind="base", version=0,
        parent_version=None, tree=ContentTree.model_validate(tree or jakes_sample.tree_data()),
        style=StyleSpec.model_validate(style or style_data()), created_by="ingest",
    )  # fmt: skip


# --------------------------------------------------------------------------- presets


def test_there_are_two_presets_and_they_are_generic() -> None:
    assert sorted(presets()) == ["classic_serif", "modern_sans"]
    assert all(p.style.adapter == "generic" for p in presets().values())


@pytest.mark.parametrize("preset", sorted(presets()))
def test_a_preset_renders(preset: str) -> None:
    tex = render(style=style_data(preset))
    assert r"\documentclass{shortlist-generic}" in tex
    assert "Jake Ryan" in tex


def test_the_class_file_ships_with_every_compile() -> None:
    assert "shortlist-generic.cls" in SUPPORT_ASSETS
    assert MARKS_ASSET in SUPPORT_ASSETS
    assert all(Path(p).is_file() for p in SUPPORT_ASSETS.values())


# --------------------------------------------------------------------------- contract


@pytest.mark.parametrize("preset", sorted(presets()))
def test_golden(preset: str, update_golden: bool) -> None:
    golden = Path(__file__).resolve().parents[1] / "golden" / "generic" / f"{preset}.tex"
    tex = render(style=style_data(preset))
    if update_golden:
        golden.parent.mkdir(parents=True, exist_ok=True)
        golden.write_text(tex, encoding="utf-8", newline="\n")
    assert tex == golden.read_text(encoding="utf-8"), "golden changed: rerun with --update-golden"


def test_same_input_same_bytes() -> None:
    assert render() == render()


def test_every_visible_node_has_a_marker() -> None:
    tree = jakes_sample.tree()
    result = ADAPTER.render(tree, StyleSpec.model_validate(style_data()))
    assert set(result.line_map) == {n.id for n in walk(tree.root) if n.kind != "document"}
    lines = result.tex.split("\n")
    for node in walk(tree.root):
        if node.kind in ("bullet", "skills_row", "contact", "paragraph"):
            first, last = result.line_map[node.id]
            assert first == last
            assert lines[first - 1].endswith(f"%@n:{node.id}")


def test_entry_cells_are_plain_text_styled_by_the_class() -> None:
    tex = render()
    assert r"\renewcommand{\slcellaL}{\bfseries}" in tex
    assert r"\renewcommand{\slcellbL}{\itshape}" in tex
    body = tex.split(r"\begin{document}")[1]
    entry_lines = [ln for ln in body.split("\n") if ln.strip().startswith(r"\resumeSubheading")]
    assert entry_lines
    assert all(r"\textbf" not in ln and r"\textit" not in ln for ln in entry_lines)


def test_text_is_escaped() -> None:
    data = jakes_sample.tree_data()
    data["root"]["children"][2]["children"][0]["children"][0]["runs"] = [
        {"text": r"50% of $5 & #1 a_b"}
    ]
    assert r"50\% of \$5 \& \#1 a\_b" in render(data)


def test_a_style_for_another_adapter_is_refused() -> None:
    style = style_data()
    style["adapter"] = "jakes"
    with pytest.raises(UnsupportedStyle):
        render(style=style)


def test_small_caps_the_font_cannot_make_are_refused() -> None:
    style = style_data("modern_sans")
    style["entry_rows"][0]["left"]["smallcaps"] = True
    with pytest.raises(UnsupportedStyle, match="small caps"):
        render(style=style)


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
    "fonts.heading.family": "xcharter",
    "fonts.name.family": "lato",
    "fonts.base_size_pt": 12.5,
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
    "heading.space_before_pt": 9,
    "heading.space_after_pt": 8,
    "entry_rows": [
        {
            "left": {"fields": ["title"], "bold": True, "size_pt": 12},
            "right": {"fields": ["dates"]},
        },
        {
            "left": {"fields": ["org"], "smallcaps": True},
            "right": {"fields": ["location"], "italic": True},
        },
    ],
    "bullets.glyph": chr(0x2013),
    "bullets.indent_pt": 20,
    "bullets.item_sep_pt": 4,
    "bullets.size_pt": 9,
    "skills.label_bold": False,
    "skills.label_suffix": " -",
    "skills.separator": " | ",
    "links.style": "colored",
    "links.show_protocol": True,
    "spacing.line_spread": 1.1,
    "spacing.section_gap_pt": 14,
    "spacing.entry_gap_pt": 9,
    "raw_preamble": r"\newcommand{\slx}{x}",
}
# Settings a change needs to show: Latin Modern has no bold small caps; a protocol only shows on
# a link with no text of its own (an entry link with no title).
CONTEXT: dict[str, dict[str, Any]] = {
    "heading.bold": {"heading.case": "upper"},
    "header.name_smallcaps": {"header.name_bold": False},
}


def test_every_supported_field_has_a_change_case() -> None:
    assert set(CHANGES) == set(SUPPORTED_FIELDS)


def _tree_with_a_bare_link() -> dict[str, Any]:
    data = jakes_sample.tree_data()
    entry = data["root"]["children"][2]["children"][0]
    entry["fields"] = {"title": "", "org": "Org", "url": "https://example.com/x/"}
    return data


@pytest.mark.parametrize("field", SUPPORTED_FIELDS)
def test_every_supported_style_field_changes_the_output(field: str) -> None:
    base = copy.deepcopy(style_data())
    for other, value in CONTEXT.get(field, {}).items():
        _set(base, other, value)
    style = copy.deepcopy(base)
    _set(style, field, CHANGES[field])
    tree = _tree_with_a_bare_link() if field == "links.show_protocol" else None
    assert render(tree, style) != render(tree, base), f"{field} had no effect"


# --------------------------------------------------------------------------- code pane


@pytest.mark.parametrize("n", range(0, 20, 3))
def test_render_parse_render_is_stable(n: int) -> None:
    tree, _ = document(n)
    v = version(tree)
    tex = ADAPTER.render(v.tree, v.style).tex
    for text in (tex, tex + "\n"):
        result = ADAPTER.parse(text, v)
        assert result.tree == v.tree
        assert result.style == v.style
        assert result.raw_nodes == []


def test_an_edited_bullet_and_entry_cell_read_back() -> None:
    v = version()
    tex = ADAPTER.render(v.tree, v.style).tex
    edited = tex.replace("Southwestern University", "Southern University", 1)
    result = ADAPTER.parse(edited, v)
    names = [n.fields.get("org") for n in walk(result.tree.root) if n.kind == "entry"]
    assert "Southern University" in names
    assert result.raw_nodes == []


def test_preamble_additions_are_kept_and_edits_refused() -> None:
    v = version()
    tex = ADAPTER.render(v.tree, v.style).tex
    added = tex.replace(r"\begin{document}", "\\newcommand{\\slmine}{1}\n\\begin{document}", 1)
    assert ADAPTER.parse(added, v).style.raw_preamble == r"\newcommand{\slmine}{1}"
    with pytest.raises(TexParseError):
        ADAPTER.parse(tex.replace(r"\slsetbase{10.5}", r"\slsetbase{11}", 1), v)


def test_a_per_section_override_cannot_carry_styling() -> None:
    style = style_data()
    plain = {"left": {"fields": ["org"]}, "right": {"fields": ["location"]}}
    style["adapter_params"] = {"entry_rows": {"education": [plain]}}
    assert "Jake Ryan" in render(style=style)
    style["adapter_params"] = {
        "entry_rows": {"education": [{**plain, "left": {"fields": ["org"], "bold": True}}]}
    }
    with pytest.raises(ValueError, match="styling comes from"):
        render(style=style)


def test_header_lines_are_kept_as_the_original_set_them() -> None:
    data = jakes_sample.tree_data()
    texts = ["AI Engineer", "123-456", "a@b.co", "Salem, MA", "github.com/a", "Portfolio"]
    data["root"]["children"][0]["children"] = [
        {"id": f"c{i}", "kind": "contact", "fields": {"type": "text", "text": t}}
        for i, t in enumerate(texts, start=1)
    ]
    style = style_data()
    style["adapter_params"] = {"header_lines": [1, 3, 2]}
    tex = render(data, style)
    lines = [ln for ln in tex.split("\n") if "%@n:c" in ln]
    tex_break = chr(92) * 2 + " "  # TeX's line break and the space after it
    breaks = [ln.startswith("    " + tex_break) for ln in lines]
    assert breaks == [False, True, False, False, True, False]  # new lines before c2 and c5
    # the edit-back is stable
    v = version(data, style)
    result = ADAPTER.parse(ADAPTER.render(v.tree, v.style).tex, v)
    assert result.tree == v.tree
    # counts that no longer add up fall back to the style's own lines
    data["root"]["children"][0]["children"].pop()
    assert render(data, style) != tex


def test_header_lines_must_be_small_positive_numbers() -> None:
    style = style_data()
    style["adapter_params"] = {"header_lines": [0, 2]}
    with pytest.raises(ValueError, match="header_lines"):
        render(style=style)


# --------------------------------------------------------------------------- empty entry rows

DATES = "June 2020 \u2013 Present"
HEAD = r"\resumeEntryHead{b}{Gitlytics}{" + DATES + "}"


def test_an_empty_entry_row_is_left_out() -> None:
    tex = render()  # the sample's projects have no org or location: row a is empty
    assert HEAD in tex
    assert r"\resumeSubheading{}{}{Gitlytics}" not in tex


def test_an_entry_head_row_edited_in_code_is_read_back() -> None:
    v = version()
    tex = ADAPTER.render(v.tree, v.style).tex
    result = ADAPTER.parse(tex.replace(HEAD, HEAD.replace("Gitlytics", "Gitlytics Pro"), 1), v)
    entry = next(n for n in walk(result.tree.root) if n.fields.get("title") == "Gitlytics Pro")
    assert entry.kind == "entry"
    assert entry.fields["dates"] == DATES


def test_an_entry_head_naming_a_row_twice_is_refused() -> None:
    v = version()
    tex = ADAPTER.render(v.tree, v.style).tex
    bad = HEAD + "\n    " + r"\resumeEntryRow{b}{Again}{}"
    with pytest.raises(TexParseError):
        ADAPTER.parse(tex.replace(HEAD, bad, 1), v)
