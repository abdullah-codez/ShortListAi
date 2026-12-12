"""Studio ops (user): one allow and one reject test per rule, change accept/reject, diff."""

from typing import Any
from uuid import UUID

import pytest
from pydantic import TypeAdapter, ValidationError

from shortlist.docmodel import validate
from shortlist.docmodel.apply import apply_edit_ops, apply_studio_ops
from shortlist.docmodel.diff import NodeDiff, diff_trees
from shortlist.docmodel.models import ContentTree, DocumentVersion, EditOp, StudioOp, StyleSpec
from shortlist.docmodel.tree import index
from shortlist.docmodel.validate import InvalidOp, Rule
from tests.docmodel_fixtures import FACTS, id_factory, version

RUN = UUID("00000000-0000-4000-8000-0000000000aa")
_STUDIO = TypeAdapter(StudioOp)


def s(**kw: Any) -> StudioOp:
    return _STUDIO.validate_python(kw)


def fake_parser(tex: str, v: DocumentVersion) -> tuple[ContentTree, StyleSpec]:
    return v.tree, v.style.model_copy(update={"raw_preamble": tex})


def studio(
    *ops: StudioOp, base: DocumentVersion | None = None, parser: bool = False
) -> DocumentVersion:
    return apply_studio_ops(
        base or version(),
        list(ops),
        new_id=id_factory("n_u"),
        parse_tex=fake_parser if parser else None,
    )


def tailored() -> DocumentVersion:
    """A tailored version with pending changes, one per reversible op kind."""

    def e(**kw: Any) -> EditOp:
        return EditOp.model_validate({"reason": "r", **kw})

    ops = [
        e(
            op_id="rw",
            op="rewrite_bullet",
            node_id="s2.e1.b1",
            text="Built 12 APIs",
            cites={"text": ["F1"]},
        ),
        e(
            op_id="add",
            op="add_bullet",
            parent_id="s2.e2",
            text="Shipped X",
            cites={"text": ["F2"]},
        ),
        e(op_id="mv", op="move", node_id="s2.e2", parent_id="s2"),
        e(op_id="hd", op="hide", node_id="s3.e1.b1"),
        e(op_id="sk", op="rewrite_skills_row", node_id="s4.r1", items=["SQL"]),
        e(op_id="sg", op="suggest", suggestion={"type": "other", "note": "Add a link"}),
    ]
    return apply_edit_ops(version(), ops, facts=FACTS, run_id=RUN, new_id=id_factory())


NEW_BULLET = {"kind": "bullet", "runs": [{"text": "Mentored two interns"}]}

CASES: list[tuple[Rule, list[dict[str, Any]], list[dict[str, Any]]]] = [
    (Rule.UNKNOWN_NODE, [{"op": "hide", "node_id": "s2.e1"}], [{"op": "hide", "node_id": "nope"}]),
    (Rule.ROOT_FIXED, [{"op": "delete", "node_id": "s5"}], [{"op": "delete", "node_id": "doc"}]),
    (Rule.ROOT_FIXED, [{"op": "pin", "node_id": "s2"}], [{"op": "pin", "node_id": "doc"}]),
    (
        Rule.HEADER_FIXED,
        [{"op": "delete", "node_id": "c1"}],
        [{"op": "delete", "node_id": "header"}],
    ),
    (
        Rule.HEADER_FIXED,
        [{"op": "move", "node_id": "s3", "parent_id": "doc", "after_id": "header"}],
        [{"op": "move", "node_id": "header", "parent_id": "doc", "after_id": "s5"}],
    ),
    (Rule.HEADER_FIXED, [{"op": "hide", "node_id": "c1"}], [{"op": "hide", "node_id": "header"}]),
    # STUDIO.md drop constraints
    (
        Rule.DROP_NOT_ALLOWED,
        [{"op": "move", "node_id": "s2.e2", "parent_id": "s5"}],  # same type
        [{"op": "move", "node_id": "s2.e2", "parent_id": "s3"}],
    ),  # experience entry into projects
    (
        Rule.DROP_NOT_ALLOWED,
        [{"op": "move", "node_id": "s3.e1.b1", "parent_id": "s2.e1"}],  # any section
        [{"op": "move", "node_id": "s3.e1.b1", "parent_id": "header"}],
    ),
    (
        Rule.DROP_NOT_ALLOWED,
        [{"op": "move", "node_id": "s4", "parent_id": "doc", "after_id": "header"}],
        [{"op": "move", "node_id": "s4", "parent_id": "doc"}],
    ),  # nothing before the header
    (
        Rule.DROP_NOT_ALLOWED,
        [{"op": "move", "node_id": "s4.r1", "parent_id": "s4"}],
        [{"op": "move", "node_id": "s4.r1", "parent_id": "s2"}],
    ),
    (
        Rule.MOVE_INTO_SELF,
        [{"op": "move", "node_id": "s2.e1.b1", "parent_id": "s2.e2"}],
        [{"op": "move", "node_id": "s2", "parent_id": "s2.e1"}],
    ),
    (
        Rule.AFTER_NOT_SIBLING,
        [{"op": "move", "node_id": "s2.e1.b1", "parent_id": "s2.e2", "after_id": "s2.e2.b1"}],
        [{"op": "move", "node_id": "s2.e1.b1", "parent_id": "s2.e2", "after_id": "s2.e1.b3"}],
    ),
    (
        Rule.RUNS_KIND,
        [{"op": "edit_runs", "node_id": "s1.p1", "runs": [{"text": "x"}]}],
        [{"op": "edit_runs", "node_id": "s2.e1", "runs": [{"text": "x"}]}],
    ),
    (
        Rule.LINK_SCHEME,
        [
            {
                "op": "edit_runs",
                "node_id": "s2.e1.b1",
                "runs": [{"text": "x", "url": "github.com/a", "underline": True, "color": "navy"}],
            },
            {"op": "edit_fields", "node_id": "s2.e1", "fields": {"url": "mailto:a@b.co"}},
            {"op": "edit_fields", "node_id": "s2.e1", "fields": {"url": ""}},  # clears the link
        ],
        [
            {
                "op": "edit_runs",
                "node_id": "s2.e1.b1",
                "runs": [{"text": "x", "url": "javascript:alert(1)"}],
            }
        ],
    ),
    (
        Rule.LINK_SCHEME,
        [{"op": "insert", "parent_id": "s2.e1", "node": NEW_BULLET}],
        [
            {
                "op": "insert",
                "parent_id": "s2.e1",
                "node": {"kind": "bullet", "runs": [{"text": "x", "url": "file:///etc/passwd"}]},
            }
        ],
    ),
    (
        Rule.ITEMS_KIND,
        [{"op": "edit_fields", "node_id": "s2.e1", "items": ["Go"]}],
        [{"op": "edit_fields", "node_id": "s2.e1.b1", "items": ["Go"]}],
    ),
    (
        Rule.ROOT_FIXED,
        [{"op": "edit_fields", "node_id": "header", "fields": {"name": "A. Example"}}],
        [{"op": "edit_fields", "node_id": "doc", "fields": {}}],
    ),
    (
        Rule.INSERT_PARENT,
        [
            {
                "op": "insert",
                "parent_id": "s2",
                "after_id": "s2.e2",
                "node": {
                    "kind": "entry",
                    "fields": {"title": "Volunteer"},
                    "children": [NEW_BULLET],
                },
            }
        ],
        [{"op": "insert", "parent_id": "header", "node": NEW_BULLET}],
    ),
    (
        Rule.INSERT_PARENT,
        [
            {
                "op": "insert",
                "parent_id": "s4",
                "node": {"kind": "skills_row", "fields": {"label": "Tools"}},
            }
        ],
        [
            {
                "op": "insert",
                "parent_id": "s2",
                "node": {"kind": "skills_row", "fields": {"label": "Tools"}},
            }
        ],
    ),
    (
        Rule.INSERT_PARENT,
        [
            {
                "op": "insert",
                "parent_id": "doc",
                "after_id": "s5",
                "node": {"kind": "section", "fields": {"title": "Awards", "type": "awards"}},
            }
        ],
        [
            {
                "op": "insert",
                "parent_id": "doc",
                "after_id": "s5",
                "node": {"kind": "header", "fields": {"name": "Twin"}},
            }
        ],
    ),
    (
        Rule.DROP_NOT_ALLOWED,
        [
            {
                "op": "insert",
                "parent_id": "doc",
                "after_id": "header",
                "node": {"kind": "section", "fields": {"title": "A", "type": "awards"}},
            }
        ],
        [
            {
                "op": "insert",
                "parent_id": "doc",
                "node": {"kind": "section", "fields": {"title": "A", "type": "awards"}},
            }
        ],
    ),
    (
        Rule.INVALID_RESULT,
        [{"op": "edit_fields", "node_id": "c1", "fields": {"type": "phone"}}],
        [{"op": "edit_fields", "node_id": "c1", "fields": {"type": "fax"}}],
    ),
    (
        Rule.INVALID_RESULT,
        [{"op": "set_style", "style": {"page": {"margins_pt": {"top": 40}}}}],
        [{"op": "set_style", "style": {"page": {"margins_pt": {"top": 10}}}}],
    ),
]


@pytest.mark.parametrize(("rule", "allowed", "rejected"), CASES, ids=[c[0].value for c in CASES])
def test_rule_allows_and_rejects(
    rule: Rule, allowed: list[dict[str, Any]], rejected: list[dict[str, Any]]
) -> None:
    studio(*[s(**o) for o in allowed])
    with pytest.raises(InvalidOp) as excinfo:
        studio(*[s(**o) for o in rejected])
    assert excinfo.value.rule is rule


def test_replace_tex_needs_the_adapter_parser() -> None:
    op = s(op="replace_tex", tex=r"\raggedbottom")
    assert studio(op, parser=True).style.raw_preamble == r"\raggedbottom"
    with pytest.raises(InvalidOp) as excinfo:
        studio(op)
    assert excinfo.value.rule is Rule.NO_TEX_PARSER


def test_change_decisions_need_a_pending_change() -> None:
    t = tailored()
    studio(s(op="accept_change", op_id="rw"), base=t)
    with pytest.raises(InvalidOp) as excinfo:
        studio(s(op="accept_change", op_id="nope"), base=t)
    assert excinfo.value.rule is Rule.CHANGE_NOT_PENDING
    accepted = studio(s(op="accept_change", op_id="rw"), base=t)
    with pytest.raises(InvalidOp):
        studio(s(op="reject_change", op_id="rw"), base=accepted)  # already decided


def test_every_rule_has_a_reject_test() -> None:
    from tests.unit import test_docmodel_edit_ops as edit_tests

    tested = {c[0] for c in CASES} | {c[0] for c in edit_tests.CASES}
    tested |= {Rule.NO_TEX_PARSER, Rule.CHANGE_NOT_PENDING, Rule.CHANGE_STALE}  # tested below
    assert set(validate.Rule) == tested


# --------------------------------------------------------------------------- change tracking


@pytest.mark.parametrize("op_id", ["rw", "add", "mv", "hd", "sk"])
def test_reject_change_restores_before(op_id: str) -> None:
    t = tailored()
    others = [c.op_id for c in t.changes if c.op_id not in (op_id, "sg")]
    rejected = studio(s(op="reject_change", op_id=op_id), base=t)
    # Rejecting one change leaves the others in place, and the tree matches "all others applied".
    expected = apply_edit_ops(
        version(),
        [EditOp.model_validate({**_op_of(c.op_id)}) for c in t.changes if c.op_id in others],
        facts=FACTS,
        run_id=RUN,
        new_id=id_factory(),
    )
    assert diff_trees(expected.tree, rejected.tree) == []
    assert {c.op_id: c.status for c in rejected.changes}[op_id] == "rejected"


def _op_of(op_id: str) -> dict[str, Any]:
    ops: dict[str, dict[str, Any]] = {
        "rw": {
            "op_id": "rw",
            "op": "rewrite_bullet",
            "node_id": "s2.e1.b1",
            "text": "Built 12 APIs",
            "cites": {"text": ["F1"]},
            "reason": "r",
        },
        "add": {
            "op_id": "add",
            "op": "add_bullet",
            "parent_id": "s2.e2",
            "text": "Shipped X",
            "cites": {"text": ["F2"]},
            "reason": "r",
        },
        "mv": {"op_id": "mv", "op": "move", "node_id": "s2.e2", "parent_id": "s2", "reason": "r"},
        "hd": {"op_id": "hd", "op": "hide", "node_id": "s3.e1.b1", "reason": "r"},
        "sk": {
            "op_id": "sk",
            "op": "rewrite_skills_row",
            "node_id": "s4.r1",
            "items": ["SQL"],
            "reason": "r",
        },
    }
    return ops[op_id]


def test_a_studio_edit_on_a_changed_node_accepts_its_change() -> None:
    t = tailored()
    edited = studio(s(op="edit_runs", node_id="s2.e1.b1", runs=[{"text": "My own words"}]), base=t)
    status = {c.op_id: c.status for c in edited.changes}
    assert status["rw"] == "accepted"
    assert status["add"] == "pending"
    node = index(edited.tree).nodes["s2.e1.b1"]
    assert (node.origin, [r.text for r in node.runs]) == ("user", ["My own words"])


def test_deleting_a_changed_node_accepts_its_changes() -> None:
    t = tailored()
    gone = studio(s(op="delete", node_id="s2.e2"), base=t)  # carries the added bullet
    status = {c.op_id: c.status for c in gone.changes}
    assert status["add"] == "accepted"
    assert status["mv"] == "accepted"


def test_studio_batch_is_one_version_and_atomic() -> None:
    base = version()
    v = studio(s(op="hide", node_id="s2.e2"), s(op="pin", node_id="s2.e1.b1"), base=base)
    assert (v.version, v.parent_version, v.created_by, v.run_id) == (1, 0, "studio", None)
    with pytest.raises(InvalidOp) as excinfo:
        studio(s(op="hide", node_id="s2.e2"), s(op="delete", node_id="doc"), base=base)
    assert excinfo.value.index == 1
    assert base == version()


def test_insert_assigns_new_ids_to_the_whole_subtree() -> None:
    v = studio(
        s(
            op="insert",
            parent_id="s5",
            node={"kind": "entry", "fields": {"title": "Volunteer"}, "children": [NEW_BULLET]},
        )
    )
    entry = index(v.tree).nodes["n_u1"]
    assert (entry.origin, [c.id for c in entry.children]) == ("user", ["n_u2"])


def test_edit_fields_can_clear_optional_fields_and_set_adapter_resets_params() -> None:
    v = studio(s(op="edit_fields", node_id="s2.e1", fields={"dates": ""}))
    assert "dates" not in index(v.tree).nodes["s2.e1"].fields
    v = studio(
        s(op="set_style", style={"adapter_params": {"x": 1}}),
        s(op="set_adapter", adapter="generic"),
    )
    assert (v.style.adapter, v.style.adapter_params) == ("generic", {})


def test_unhide_restores_a_hidden_node() -> None:
    v = studio(s(op="unhide", node_id="s2.e1.b3"))
    assert index(v.tree).nodes["s2.e1.b3"].hidden is False


# --------------------------------------------------------------------------- diff


def test_diff_reports_every_kind_of_change() -> None:
    t = tailored()
    diffs = set(diff_trees(version().tree, t.tree))
    assert NodeDiff("n_test1", "added") in diffs
    assert NodeDiff("s2.e2", "moved") in diffs
    assert NodeDiff("s3.e1.b1", "hidden") in diffs
    assert NodeDiff("s2.e1.b1", "changed", ("runs", "origin", "evidence")) in diffs
    gone = studio(s(op="delete", node_id="s5"))
    assert diff_trees(version().tree, gone.tree) == [NodeDiff("s5", "removed")]
    assert diff_trees(t.tree, t.tree) == []


def test_reject_of_a_change_whose_node_is_gone_is_stale() -> None:
    t = tailored()
    stale = t.model_copy(
        update={
            "changes": [
                c.model_copy(update={"node_id": "s9.gone"}) if c.op_id == "rw" else c
                for c in t.changes
            ]
        }
    )
    studio(s(op="reject_change", op_id="hd"), base=t)
    with pytest.raises(InvalidOp) as excinfo:
        studio(s(op="reject_change", op_id="rw"), base=stale)
    assert excinfo.value.rule is Rule.CHANGE_STALE


def test_reject_of_a_move_whose_original_parent_is_gone_is_stale() -> None:
    t = tailored()
    moved = next(c for c in t.changes if c.op_id == "mv")
    stale = t.model_copy(
        update={
            "changes": [
                moved.model_copy(update={"before": {"parent_id": "s9", "after_id": None}})
                if c.op_id == "mv"
                else c
                for c in t.changes
            ]
        }
    )
    with pytest.raises(InvalidOp) as excinfo:
        studio(s(op="reject_change", op_id="mv"), base=stale)
    assert excinfo.value.rule is Rule.CHANGE_STALE


def test_unhiding_a_tailoring_hide_rejects_it() -> None:
    v = studio(s(op="unhide", node_id="s3.e1.b1"), base=tailored())
    assert {c.op_id: c.status for c in v.changes}["hd"] == "rejected"
    assert index(v.tree).nodes["s3.e1.b1"].hidden is False


@pytest.mark.parametrize(
    ("op", "rule"),
    [
        ({"op": "move", "node_id": "s1.p1", "parent_id": "s2"}, Rule.DROP_NOT_ALLOWED),
        ({"op": "insert", "parent_id": "s2", "node": {"kind": "paragraph"}}, Rule.INSERT_PARENT),
        (
            {
                "op": "insert",
                "parent_id": "doc",
                "after_id": "s5",
                "node": {"kind": "section", "fields": {"title": "No type"}},
            },
            Rule.INVALID_RESULT,
        ),
        ({"op": "edit_runs", "node_id": "s1.p1", "runs": [{"text": "a" + chr(7)}]}, None),
    ],
)
def test_paragraph_placement_and_invalid_new_nodes(op: dict[str, Any], rule: Rule | None) -> None:
    if rule is None:  # rejected while parsing the op itself: Run refuses the control character
        with pytest.raises(ValueError, match="control character"):
            s(**op)
        return
    with pytest.raises(InvalidOp) as excinfo:
        studio(s(**op))
    assert excinfo.value.rule is rule
    studio(s(op="insert", parent_id="s1", after_id="s1.p1", node={"kind": "paragraph"}))


def test_studio_moves_of_contacts_paragraphs_and_raw_nodes() -> None:
    v = studio(
        s(op="insert", parent_id="s2.e1", node={"kind": "raw", "latex": "x"}),
        s(op="move", node_id="n_u1", parent_id="s3"),
        s(
            op="insert",
            parent_id="header",
            after_id="c1",
            node={"kind": "contact", "fields": {"type": "phone", "text": "555-0100"}},
        ),
        s(op="move", node_id="n_u2", parent_id="header"),
    )
    ix = index(v.tree)
    assert ix.parent["n_u1"] == "s3"
    assert [c.id for c in ix.nodes["header"].children] == ["n_u2", "c1", "c2"]


def test_move_within_the_same_parent_keeps_order_exact() -> None:
    v = studio(s(op="move", node_id="s2.e1.b1", parent_id="s2.e1", after_id="s2.e1.b2"))
    assert [c.id for c in index(v.tree).nodes["s2.e1"].children] == [
        "s2.e1.b2",
        "s2.e1.b1",
        "s2.e1.b3",
    ]


def test_diff_doesnt_report_neighbours_of_an_insert_or_delete_as_moved() -> None:
    v = studio(
        s(op="delete", node_id="s2.e1.b1"), s(op="insert", parent_id="s2.e1", node=NEW_BULLET)
    )
    kinds = {(d.node_id, d.kind) for d in diff_trees(version().tree, v.tree)}
    assert kinds == {("s2.e1.b1", "removed"), ("n_u1", "added")}


def test_an_entry_switches_to_numbers_and_back() -> None:
    numbered = studio(s(op="edit_fields", node_id="s2.e1", fields={"list": "number"}))
    assert index(numbered.tree).nodes["s2.e1"].fields["list"] == "number"
    plain = studio(s(op="edit_fields", node_id="s2.e1", fields={"list": ""}), base=numbered)
    assert "list" not in index(plain.tree).nodes["s2.e1"].fields
    with pytest.raises(InvalidOp):
        studio(s(op="edit_fields", node_id="s2.e1", fields={"list": "roman"}))
    with pytest.raises(InvalidOp):
        studio(s(op="edit_fields", node_id="s2.e1.b1", fields={"list": "number"}))


def test_a_user_bullet_keeps_its_marks() -> None:
    runs = [
        {"text": "Led ", "bold": True},
        {"text": "the launch", "color": "teal", "underline": True},
    ]
    v = studio(
        s(op="insert", parent_id="s2.e1", after_id="s2.e1.b1",
          node={"kind": "bullet", "runs": runs}),
    )  # fmt: skip
    added = [n for n in index(v.tree).nodes.values() if n.id.startswith("n_u")]
    assert len(added) == 1
    assert added[0].origin == "user"
    assert [(r.text, r.bold, r.color, r.underline) for r in added[0].runs] == [
        ("Led ", True, None, False),
        ("the launch", False, "teal", True),
    ]


def test_the_user_styles_a_heading_and_clears_it() -> None:
    styled = studio(
        s(op="edit_fields", node_id="s2", styles={"title": {"color": "subtitle", "bold": False}})
    )
    node = index(styled.tree).nodes["s2"]
    assert node.field_styles["title"].color == "subtitle"
    assert node.field_styles["title"].bold is False
    assert node.origin == "user"
    cleared = studio(s(op="edit_fields", node_id="s2", styles={"title": {}}), base=styled)
    assert index(cleared.tree).nodes["s2"].field_styles == {}


def test_only_text_fields_take_a_style() -> None:
    with pytest.raises(InvalidOp):  # a section's type isn't text on the page
        studio(s(op="edit_fields", node_id="s2", styles={"type": {"bold": True}}))
    with pytest.raises(InvalidOp):  # a bullet's text is runs, styled in place
        studio(s(op="edit_fields", node_id="s2.e1.b1", styles={"text": {"bold": True}}))
    with pytest.raises(ValidationError):
        s(op="edit_fields", node_id="s2", styles={"title": {"color": "red"}})


def test_clearing_a_field_drops_its_style() -> None:
    styled = studio(s(op="edit_fields", node_id="s2.e1", styles={"location": {"italic": True}}))
    cleared = studio(s(op="edit_fields", node_id="s2.e1", fields={"location": ""}), base=styled)
    node = index(cleared.tree).nodes["s2.e1"]
    assert "location" not in node.fields
    assert "location" not in node.field_styles
