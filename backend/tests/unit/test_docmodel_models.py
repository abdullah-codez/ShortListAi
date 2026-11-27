"""docmodel models: tree structure, per-kind fields, style bounds, versions, upgrade, seeds."""

import copy
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from shortlist.docmodel.models import ContentTree, DocumentVersion, StyleSpec
from shortlist.docmodel.text import tree_text
from shortlist.docmodel.upgrade import UnknownSchemaVersion, upgrade
from tests.docmodel_fixtures import style_data, tree_data, version
from tests.paths import REPO_ROOT


def _tree(mutate: Any) -> dict[str, Any]:
    data = copy.deepcopy(tree_data())
    mutate(data["root"])
    return data


def _section(root: dict[str, Any], sid: str) -> dict[str, Any]:
    return next(c for c in root["children"] if c["id"] == sid)


def test_fixture_tree_is_valid() -> None:
    ContentTree.model_validate(tree_data())


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: r.update(kind="section", fields={"title": "x", "type": "custom"}),  # root kind
        lambda r: r["children"].pop(0),  # no header
        lambda r: r["children"].reverse(),  # header not first
        lambda r: r["children"].append(copy.deepcopy(r["children"][0])),  # two headers / dup ids
        lambda r: _section(r, "s2")["children"].append({"id": "s2.e1", "kind": "entry"}),  # dup id
        lambda r: r["children"].append({"id": "x", "kind": "bullet"}),  # bullet in document
        lambda r: _section(r, "s2")["children"].append(
            {"id": "x", "kind": "skills_row", "fields": {"label": "L"}}
        ),  # skills_row outside skills
        lambda r: _section(r, "s2")["children"].append(
            {"id": "x", "kind": "contact", "fields": {"type": "email", "text": "a"}}
        ),  # contact in a section
        lambda r: r["children"][0]["fields"].clear(),  # header without name
        lambda r: r["children"][0]["children"][0]["fields"].update(type="fax"),  # contact type
        lambda r: _section(r, "s2")["fields"].update(type="hobbies"),  # section type
        lambda r: _section(r, "s2")["fields"].update(colour="red"),  # field not allowed
        lambda r: _section(r, "s2")["children"][0].update(runs=[{"text": "x"}]),  # runs on entry
        lambda r: _section(r, "s1")["children"][0].update(items=["x"]),  # items on paragraph
        lambda r: _section(r, "s2")["children"].append({"id": "x", "kind": "raw"}),  # raw w/o latex
        lambda r: _section(r, "s1")["children"][0].update(latex="\\x"),  # latex on paragraph
        lambda r: r.update(extra=1),  # unknown key
        lambda r: _section(r, "s2").update(id="has space"),  # bad id
    ],
)
def test_invalid_trees_are_rejected(mutate: Any) -> None:
    with pytest.raises(ValidationError):
        ContentTree.model_validate(_tree(mutate))


def test_raw_nodes_are_allowed_in_every_container() -> None:
    def add_raw(r: dict[str, Any]) -> None:
        r["children"].append({"id": "x1", "kind": "raw", "latex": "\\vspace{2pt}"})
        r["children"][0]["children"].append({"id": "x2", "kind": "raw", "latex": "x"})
        _section(r, "s2")["children"].append({"id": "x3", "kind": "raw", "latex": "x"})
        _section(r, "s2")["children"][0]["children"].append(
            {"id": "x4", "kind": "raw", "latex": "x"}
        )

    ContentTree.model_validate(_tree(add_raw))


@pytest.mark.parametrize(
    ("path", "value", "ok"),
    [
        (("page", "margins_pt", "top"), 18, True),
        (("page", "margins_pt", "top"), 17.9, False),
        (("page", "margins_pt", "left"), 72, True),
        (("page", "margins_pt", "left"), 72.1, False),
        (("fonts", "base_size_pt"), 8, True),
        (("fonts", "base_size_pt"), 13.5, False),
        (("fonts", "body", "family"), "Latin Modern", False),
        (("colors",), {"text": "#12ab9F"}, True),
        (("colors",), {"text": "red"}, False),
        (("entry_rows",), [], False),
        (("entry_rows",), [{"left": {"fields": ["title"]}}] * 4, False),
        (("bullets",), {"glyph": "none"}, True),
        (("bullets",), {"glyph": "*"}, False),
        (("spacing",), {"line_spread": 1.6}, False),
        (("adapter",), "Jakes!", False),
    ],
)
def test_style_bounds(path: tuple[str, ...], value: Any, ok: bool) -> None:
    data = style_data()
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    if ok:
        StyleSpec.model_validate(data)
    else:
        with pytest.raises(ValidationError):
            StyleSpec.model_validate(data)


def test_version_lineage() -> None:
    version(version=3, parent_version=2)
    for bad in (
        {"version": 0, "parent_version": 0},
        {"version": 2, "parent_version": None},
        {"version": 2, "parent_version": 2},
    ):
        with pytest.raises(ValidationError):
            version(**bad)


def test_models_are_frozen() -> None:
    v = version()
    with pytest.raises(ValidationError):
        v.version = 9


def test_upgrade_accepts_v1_and_rejects_unknown_versions() -> None:
    data = version().model_dump(mode="json")
    assert upgrade(data) == version()
    with pytest.raises(UnknownSchemaVersion):
        upgrade({**data, "schema_version": 2})


def test_tree_text_includes_hidden_unless_asked() -> None:
    tree = version().tree
    assert "Old bullet" in tree_text(tree)
    assert "Old bullet" not in tree_text(tree, include_hidden=False)
    assert "Built REST APIs" in tree_text(tree, include_hidden=False)


@pytest.mark.parametrize(
    "path", sorted((REPO_ROOT / "corpus" / "tailoring" / "resumes").glob("*.tree.json"))
)
def test_seed_case_resumes_validate_against_the_tree_schema(path: Path) -> None:
    tree = ContentTree.model_validate_json(path.read_text(encoding="utf-8"))
    assert tree.root.children[0].kind == "header"


def test_document_version_round_trips_through_json() -> None:
    v = version()
    assert DocumentVersion.model_validate_json(v.model_dump_json()) == v
