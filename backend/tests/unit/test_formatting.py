"""Studio formatting (DOCUMENT_MODEL.md → Content tree): underline, palette colour, links on any
run, and numbered lists. Defaults render byte-identically (the other goldens prove that); this
file pins the formatted output, its parse round trip, and the link policy."""

import uuid
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from shortlist.adapters.escape import href_target
from shortlist.adapters.generic.presets import presets
from shortlist.adapters.generic.render import GenericAdapter
from shortlist.adapters.jakes.parse import parse_runs
from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.docmodel.links import link_problem
from shortlist.docmodel.models import ContentTree, DocumentVersion, Node, Run, StyleSpec
from shortlist.docmodel.palette import PALETTE
from tests import jakes_sample

GOLDEN = Path(__file__).resolve().parents[1] / "golden"
FORMATTED_RUNS: list[dict[str, Any]] = [
    {"text": "Built "},
    {"text": "a REST API", "bold": True},
    {"text": " with "},
    {"text": "FastAPI", "italic": True, "url": "https://fastapi.tiangolo.com"},
    {"text": " used by "},
    {"text": "40 teams", "underline": True},
    {"text": " across "},
    {"text": "campus", "color": "navy"},
    {"text": " ("},
    {"text": "demo", "bold": True, "italic": True, "underline": True, "color": "teal",
     "url": "https://example.com/demo"},
    {"text": ")"},
]  # fmt: skip


def _find(node: dict[str, Any], node_id: str) -> dict[str, Any]:
    if node["id"] == node_id:
        return node
    for child in node.get("children", []):
        try:
            return _find(child, node_id)
        except KeyError:
            continue
    raise KeyError(node_id)


def formatted_tree() -> dict[str, Any]:
    data = jakes_sample.tree_data()
    entry = _find(data["root"], "s2.e1")
    entry["fields"]["list"] = "number"
    entry["children"][0]["runs"] = FORMATTED_RUNS
    for node_id, styles in FIELD_STYLES.items():
        _find(data["root"], node_id)["field_styles"] = styles
    return data


# Every styled field kind, and both ways of overriding the template (bold off, italic off).
FIELD_STYLES: dict[str, dict[str, Any]] = {
    "header": {"name": {"color": "navy"}},
    "c2": {"text": {"italic": True}},
    "c3": {"text": {"color": "subtitle"}},
    "c4": {"text": {"underline": True}},  # a link the style underlines: underlined once
    "s1": {"title": {"color": "maroon", "underline": True}},
    "s2.e1": {"title": {"bold": False, "underline": True}, "org": {"color": "subtitle"}},
    "s2.e2": {"dates": {"italic": False, "color": "gray"}},
    "s3.e1": {"title": {"color": "teal"}},
    "s4.r1": {"label": {"italic": True, "color": "purple"}},
    "s4.r2": {"label": {"bold": False}},
}


def _style(adapter: str) -> dict[str, Any]:
    if adapter == "jakes":
        return jakes_sample.style_data()
    return presets()["classic_serif"].style.model_dump(mode="json", exclude_none=True)


ADAPTERS: dict[str, JakesAdapter | GenericAdapter] = {
    "jakes": JakesAdapter(),
    "generic": GenericAdapter(),
}


def _version(adapter: str, tree: dict[str, Any] | None = None) -> DocumentVersion:
    return DocumentVersion(
        document_id=uuid.uuid4(), resume_id=uuid.uuid4(), kind="base", version=0,
        parent_version=None, tree=ContentTree.model_validate(tree or formatted_tree()),
        style=StyleSpec.model_validate(_style(adapter)), created_by="ingest",
    )  # fmt: skip


def _tex(adapter: str, tree: dict[str, Any] | None = None) -> str:
    v = _version(adapter, tree)
    return ADAPTERS[adapter].render(v.tree, v.style).tex


# --------------------------------------------------------------------------- rendering


@pytest.mark.parametrize("adapter", sorted(ADAPTERS))
def test_formatting_golden(adapter: str, update_golden: bool) -> None:
    tex = _tex(adapter)
    golden = GOLDEN / adapter / "formatting.tex"
    if update_golden:
        golden.write_text(tex, encoding="utf-8", newline="")
    assert tex == golden.read_text(encoding="utf-8"), "golden changed: rerun with --update-golden"


@pytest.mark.parametrize("adapter", sorted(ADAPTERS))
def test_the_preamble_loads_only_what_the_body_uses(adapter: str) -> None:
    tex = _tex(adapter)
    assert r"\definecolor{slcnavy}" in tex
    assert r"\definecolor{slcteal}" in tex
    assert r"\definecolor{slcgreen}" not in tex
    assert r"\usepackage[normalem]{ulem}" in tex
    assert r"\resumeNumListStart" in tex
    plain = _tex(adapter, jakes_sample.tree_data())
    assert "slcnavy" not in plain
    assert "ulem" not in plain
    assert "NumList" not in plain


def test_a_run_nests_innermost_first() -> None:
    style = _style("generic")
    style["links"]["style"] = "plain"  # so \uline is the run's own underline
    tex = (
        ADAPTERS["generic"]
        .render(ContentTree.model_validate(formatted_tree()), StyleSpec.model_validate(style))
        .tex
    )
    assert (
        r"\textbf{\textit{\href{https://example.com/demo}{\textcolor{slcteal}{\uline{demo}}}}}"
        in tex
    )
    assert r"\textcolor{slcnavy}{campus}" in tex


def test_a_link_the_style_underlines_is_not_underlined_twice() -> None:
    tex = _tex("jakes")  # Jake's underlines links
    assert r"\href{https://example.com/demo}{\underline{\textcolor{slcteal}{demo}}}" in tex
    assert r"\uline{demo}" not in tex
    assert r"\uline{40 teams}" in tex


def test_the_palette_hex_reaches_the_preamble() -> None:
    r, g, b = (int(PALETTE["navy"][i : i + 2], 16) / 255 for i in (1, 3, 5))
    assert f"\\definecolor{{slcnavy}}{{rgb}}{{{r:.4f},{g:.4f},{b:.4f}}}" in _tex("jakes")


def test_only_the_numbered_entry_is_numbered() -> None:
    tex = _tex("jakes")
    assert tex.count(r"\resumeNumListStart") == 2  # the newcommand and the one entry
    assert tex.count(r"\resumeItemListStart") >= 4


def test_jakes_defines_the_numbered_list_and_generic_leaves_it_to_its_class() -> None:
    assert r"\newcommand{\resumeNumListStart}" in _tex("jakes")
    assert r"\newcommand{\resumeNumListStart}" not in _tex("generic")
    cls = Path(__file__).resolve().parents[2] / "src/shortlist/compile/shortlist-generic.cls"
    assert r"\newcommand{\resumeNumListStart}" in cls.read_text(encoding="utf-8")


@pytest.mark.parametrize("adapter", sorted(ADAPTERS))
def test_the_output_is_deterministic(adapter: str) -> None:
    assert _tex(adapter) == _tex(adapter)


# --------------------------------------------------------------------------- parse round trip


@pytest.mark.parametrize("adapter", sorted(ADAPTERS))
def test_render_parse_render_is_stable(adapter: str) -> None:
    v = _version(adapter)
    tex = ADAPTERS[adapter].render(v.tree, v.style).tex
    parsed = ADAPTERS[adapter].parse(tex, v)
    assert ADAPTERS[adapter].render(parsed.tree, parsed.style).tex == tex


@pytest.mark.parametrize(
    "tex",
    [
        r"\textbf{\textit{\href{https://example.com/demo}{\textcolor{slcteal}{\uline{demo}}}}}",
        r"\textbf{\textit{\textcolor{slcteal}{\href{https://example.com/demo}{\uline{demo}}}}}",
    ],
)
def test_parse_runs_reads_every_mark_back(tex: str) -> None:
    assert parse_runs(tex) == [
        {"text": "demo", "bold": True, "italic": True, "underline": True, "color": "teal",
         "url": "https://example.com/demo"},
    ]  # fmt: skip


# --------------------------------------------------------------------------- the model


@pytest.mark.parametrize("color", sorted(PALETTE))
def test_a_run_takes_every_palette_colour(color: str) -> None:
    assert Run.model_validate({"text": "x", "color": color}).color == color


@pytest.mark.parametrize("color", ["red", "#123456", "Navy", ""])
def test_a_run_refuses_a_colour_off_the_palette(color: str) -> None:
    with pytest.raises(ValidationError):
        Run.model_validate({"text": "x", "color": color})


@pytest.mark.parametrize("kind", ["entry", "section"])
def test_list_number_is_allowed_on_entries_and_sections(kind: str) -> None:
    tree = formatted_tree()
    target = _find(tree["root"], "s2" if kind == "section" else "s2.e1")
    target["fields"]["list"] = "number"
    ContentTree.model_validate(tree)


@pytest.mark.parametrize("value", ["roman", "bullet", ""])
def test_list_takes_only_number(value: str) -> None:
    tree = formatted_tree()
    _find(tree["root"], "s2.e1")["fields"]["list"] = value
    with pytest.raises(ValidationError):
        ContentTree.model_validate(tree)


def test_list_is_refused_on_other_kinds() -> None:
    tree = jakes_sample.tree_data()
    _find(tree["root"], "s4.r1")["fields"]["list"] = "number"
    with pytest.raises(ValidationError):
        ContentTree.model_validate(tree)


def test_a_bullet_has_no_list_field() -> None:
    with pytest.raises(ValidationError):
        Node.model_validate(
            {"id": "b", "kind": "bullet", "fields": {"list": "number"}, "runs": [{"text": "x"}]}
        )


# --------------------------------------------------------------------------- link policy

LINKS = [
    "https://example.com", "http://example.com/a?b=c", "mailto:a@b.co", "tel:+1 555 0100",
    "example.com", "example.com:8080/x", "a@b.co", "//example.com", "HTTPS://EXAMPLE.COM",
    "javascript:alert(1)", "file:///etc/passwd", "data:text/html,x", "ftp://x.org", "vbscript:x",
    "https://", "mailto:", "", "   ",
]  # fmt: skip


@pytest.mark.parametrize("url", LINKS)
def test_the_link_policy_matches_the_renderer(url: str) -> None:
    """A link the studio accepts is one the adapter links, and the reverse (docmodel can't
    import adapters, so this test keeps the two copies of the policy in step)."""
    assert (link_problem(url) is None) == (href_target(url) is not None)


# --------------------------------------------------------------------------- field styles


@pytest.mark.parametrize("adapter", sorted(ADAPTERS))
def test_field_styles_wrap_the_field(adapter: str) -> None:
    tex = _tex(adapter)
    assert r"\textcolor{slcnavy}{" in tex  # the name
    assert r"\textmd{\uline{" in tex  # an entry title with the template's bold turned off
    assert r"\textcolor{slcsubtitle}{" in tex
    assert r"\textup{\textcolor{slcgray}{" in tex  # dates with the template's italic off
    assert r"\definecolor{slcsubtitle}{rgb}{0.4,0.4,0.4}" in tex


@pytest.mark.parametrize("adapter", sorted(ADAPTERS))
@pytest.mark.parametrize(
    ("node_id", "field", "old", "new"),
    [
        ("s2.e1", "org", r"Texas A\&M University", "Texas State University"),
        ("s2.e1", "title", "Undergraduate Research Assistant", "Research Assistant"),
        ("s1", "title", "Education", "Studies"),
        ("c3", "text", "linkedin.com/in/jake}", "linkedin.com/in/jake-ryan}"),
        ("s4.r1", "label", "Languages", "Programming Languages"),
    ],
)
def test_editing_a_styled_field_in_code_keeps_its_style(
    adapter: str, node_id: str, field: str, old: str, new: str
) -> None:
    v = _version(adapter)
    tex = ADAPTERS[adapter].render(v.tree, v.style).tex
    if old not in tex:  # a heading printed in capitals
        old, new = old.upper(), new.upper()
    assert old in tex, (adapter, old)
    parsed = ADAPTERS[adapter].parse(tex.replace(old, new, 1), v)
    node = next(n for n in _walk(parsed.tree.root) if n.id == node_id)
    base = next(n for n in _walk(v.tree.root) if n.id == node_id)
    assert node.kind != "raw"
    assert node.field_styles == base.field_styles
    assert new.rstrip("}").lower().replace("\\", "") in node.fields[field].lower()


def _walk(node: Node) -> list[Node]:
    out = [node]
    for child in node.children:
        out += _walk(child)
    return out


def test_peel_undoes_styled() -> None:
    from shortlist.adapters.jakes.parse import _peel

    assert _peel(r"\textbf{\textup{\textcolor{slcsubtitle}{\uline{Acme}}}}") == (
        "Acme",
        {"bold": True, "italic": False, "color": "subtitle", "underline": True},
    )
    assert _peel(r"\textbf{A}\textbf{B}") == (r"\textbf{A}\textbf{B}", {})  # not one wrapper
    assert _peel(r"\textcolor{slcred}{A}") == (r"\textcolor{slcred}{A}", {})  # off the palette
    assert _peel("plain") == ("plain", {})


@pytest.mark.parametrize("adapter", sorted(ADAPTERS))
def test_a_linked_field_the_style_underlines_is_underlined_once(adapter: str) -> None:
    tex = _tex(adapter)  # both fixtures' styles underline links
    assert r"\uline{github.com/jake}" not in tex
    assert r"{\underline{github.com/jake}}" in tex


@pytest.mark.parametrize("adapter", sorted(ADAPTERS))
def test_a_linked_fields_own_underline_survives_a_code_edit(adapter: str) -> None:
    v = _version(adapter)  # the link style underlines, so c4 prints no \uline of its own
    tex = ADAPTERS[adapter].render(v.tree, v.style).tex
    parsed = ADAPTERS[adapter].parse(tex.replace("github.com/jake}", "github.com/jakeryan}"), v)
    c4 = next(n for n in _walk(parsed.tree.root) if n.id == "c4")
    assert c4.fields["text"] == "github.com/jakeryan"
    assert c4.field_styles["text"].underline is True


@pytest.mark.parametrize("adapter", sorted(ADAPTERS))
@pytest.mark.parametrize(
    ("new", "expected"),
    [(r"\textcolor{slcteal}{Jake Ryan}", {"color": "teal"}), ("Jake Ryan", None)],
)
def test_the_names_style_changes_in_code(
    adapter: str, new: str, expected: dict[str, Any] | None
) -> None:
    v = _version(adapter)
    tex = ADAPTERS[adapter].render(v.tree, v.style).tex
    old = r"\textcolor{slcnavy}{Jake Ryan}"
    assert old in tex
    header = ADAPTERS[adapter].parse(tex.replace(old, new, 1), v).tree.root.children[0]
    assert header.fields["name"] == "Jake Ryan"
    if expected is None:
        assert "name" not in header.field_styles
    else:
        assert header.field_styles["name"].model_dump(exclude_defaults=True) == expected


@pytest.mark.parametrize("adapter", sorted(ADAPTERS))
def test_a_label_that_starts_with_an_escaped_character_parses(adapter: str) -> None:
    tree = formatted_tree()
    _find(tree["root"], "s4.r1").pop("field_styles")  # a bare label, not wrapped
    v = _version(adapter, tree)
    style = v.style.model_copy(
        update={"skills": v.style.skills.model_copy(update={"label_bold": False})}
    )
    v = v.model_copy(update={"style": style})
    tex = ADAPTERS[adapter].render(v.tree, v.style).tex
    old = "{Languages}" if "{Languages}" in tex else "Languages"
    edited = tex.replace(old, old.replace("Languages", r"\$Languages"), 1)
    parsed = ADAPTERS[adapter].parse(edited, v)
    row = next(n for n in _walk(parsed.tree.root) if n.id == "s4.r1")
    assert row.kind == "skills_row"
    assert row.fields["label"] == "$Languages"
