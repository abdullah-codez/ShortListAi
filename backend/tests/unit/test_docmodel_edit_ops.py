"""Tailoring edit ops: one allow and one reject test per rule (DOCUMENT_MODEL.md, TESTING.md)."""

from typing import Any
from uuid import UUID

import pytest

from shortlist.docmodel.apply import apply_edit_ops, text_to_runs
from shortlist.docmodel.models import EditOp
from shortlist.docmodel.tree import index, walk
from shortlist.docmodel.validate import InvalidOp, Rule
from tests.docmodel_fixtures import FACTS, id_factory, version

RUN = UUID("00000000-0000-4000-8000-0000000000aa")


def op(**kw: Any) -> EditOp:
    kw.setdefault("op_id", "o1")
    kw.setdefault("reason", "Matches the JD")
    return EditOp.model_validate(kw)


def rewrite(node_id: str = "s2.e1.b1", **kw: Any) -> EditOp:
    base: dict[str, Any] = {
        "op": "rewrite_bullet",
        "node_id": node_id,
        "text": "Built 12 REST APIs",
        "cites": {"text": ["F1"]},
    }
    return op(**{**base, **kw})


def run(*ops: EditOp, **kw: Any) -> Any:
    return apply_edit_ops(version(), list(ops), facts=FACTS, run_id=RUN, new_id=id_factory(), **kw)


# (rule, allowed ops, rejected ops). Each row is one allow and one reject case for that rule.
CASES: list[tuple[Rule, list[EditOp], list[EditOp]]] = [
    (
        Rule.DUPLICATE_OP_ID,
        [rewrite(), rewrite("s2.e2.b1", op_id="o2", cites={"text": ["F2"]})],
        [rewrite(), rewrite("s2.e2.b1", cites={"text": ["F2"]})],
    ),
    (Rule.UNKNOWN_NODE, [rewrite()], [rewrite("nope")]),
    (Rule.WRONG_ARGS, [rewrite()], [rewrite(items=["x"])]),
    (
        Rule.WRONG_ARGS,
        [op(op="suggest", suggestion={"type": "other"})],
        [op(op="suggest", suggestion={"type": "other"}, cites={"text": ["F1"]})],
    ),
    (Rule.NO_REASON, [rewrite()], [rewrite(reason="   ")]),
    (Rule.PINNED, [rewrite()], [rewrite("s2.e1.b2")]),
    (Rule.CITES_TEXT, [rewrite()], [rewrite(cites={})]),
    (Rule.CITES_UNKNOWN, [rewrite()], [rewrite(cites={"text": ["F99"]})]),
    (Rule.TEXT_LENGTH, [rewrite(text="x" * 300)], [rewrite(text="x" * 301)]),
    (Rule.TEXT_LENGTH, [rewrite()], [rewrite(text="   ")]),
    (Rule.REWRITE_TARGET, [rewrite()], [rewrite("s1.p1")]),
    (
        Rule.ADD_PARENT,
        [op(op="add_bullet", parent_id="s2.e1", text="New", cites={"text": ["F2"]})],
        [op(op="add_bullet", parent_id="s2", text="New", cites={"text": ["F2"]})],
    ),
    # F4 only backs a hidden bullet, so it's free; F1 backs the visible "Built REST APIs".
    (
        Rule.ADD_DUPLICATE_BASIS,
        [op(op="add_bullet", parent_id="s2.e1", text="New", cites={"text": ["F4"]})],
        [op(op="add_bullet", parent_id="s2.e1", text="New", cites={"text": ["F1"]})],
    ),
    (
        Rule.AFTER_NOT_SIBLING,
        [
            op(
                op="add_bullet",
                parent_id="s2.e1",
                after_id="s2.e1.b1",
                text="New",
                cites={"text": ["F2"]},
            )
        ],
        [
            op(
                op="add_bullet",
                parent_id="s2.e1",
                after_id="s2.e2.b1",
                text="New",
                cites={"text": ["F2"]},
            )
        ],
    ),
    (
        Rule.MOVE_TARGET,
        [op(op="move", node_id="s2.e1.b1", parent_id="s2.e1", after_id="s2.e1.b3")],
        [op(op="move", node_id="s3", parent_id="doc", after_id="header")],
    ),
    (
        Rule.MOVE_SCOPE,
        [op(op="move", node_id="s2.e2.b1", parent_id="s2.e1")],
        [op(op="move", node_id="s2.e1.b1", parent_id="s3.e1")],
    ),
    (
        Rule.MOVE_SCOPE,
        [op(op="move", node_id="s2.e2", parent_id="s2")],
        [op(op="move", node_id="s2.e2", parent_id="s5")],
    ),  # sections stay put: no cross-section entries
    (
        Rule.PINNED,
        [op(op="move", node_id="s2.e1.b1", parent_id="s2.e2")],
        [op(op="move", node_id="s2.e1.b2", parent_id="s2.e2")],
    ),
    (Rule.HIDE_TARGET, [op(op="hide", node_id="s2.e2")], [op(op="hide", node_id="s2")]),
    (Rule.HIDE_TARGET, [op(op="hide", node_id="s2.e1.b1")], [op(op="hide", node_id="c1")]),
    (Rule.HIDE_TARGET, [op(op="hide", node_id="s2.e1.b1")], [op(op="hide", node_id="header")]),
    (
        Rule.SKILLS_TARGET,
        [op(op="rewrite_skills_row", node_id="s4.r1", items=["SQL"])],
        [op(op="rewrite_skills_row", node_id="s2.e1", items=["SQL"])],
    ),
    (
        Rule.TECH_TARGET,
        [op(op="rewrite_tech", node_id="s2.e1", items=["Python"])],
        [op(op="rewrite_tech", node_id="s4.r1", items=["Python"])],
    ),
    (
        Rule.ITEMS_CITED,
        [
            op(
                op="rewrite_skills_row",
                node_id="s4.r1",
                items=["SQL", "Python", "Go"],
                cites={"Go": ["F2"]},
            )
        ],
        [op(op="rewrite_skills_row", node_id="s4.r1", items=["SQL", "Python", "Go"])],
    ),
    (
        Rule.ITEMS_CITED,
        [op(op="rewrite_tech", node_id="s2.e1", items=[])],  # removal needs no cite
        [op(op="rewrite_tech", node_id="s2.e1", items=["Python", "Rust"])],
    ),
    (
        Rule.SUMMARY_TARGET,
        [
            op(
                op="rewrite_summary",
                node_id="s1.p1",
                text="Backend engineer.",
                cites={"text": ["F2"]},
            )
        ],
        [op(op="rewrite_summary", node_id="s2.e1.b1", text="Summary", cites={"text": ["F2"]})],
    ),
    (
        Rule.CITES_TEXT,
        [op(op="rewrite_summary", node_id="s1.p1", text="x", cites={"text": ["F2"]})],
        [op(op="rewrite_summary", node_id="s1.p1", text="x")],
    ),
    (
        Rule.SUGGEST_SHAPE,
        [op(op="suggest", suggestion={"type": "section_order", "order": ["s3", "s2"]})],
        [op(op="suggest", suggestion={"type": "reorder_everything"})],
    ),
]


@pytest.mark.parametrize(("rule", "allowed", "rejected"), CASES, ids=[c[0].value for c in CASES])
def test_rule_allows_and_rejects(rule: Rule, allowed: list[EditOp], rejected: list[EditOp]) -> None:
    run(*allowed)
    with pytest.raises(InvalidOp) as excinfo:
        run(*rejected)
    assert excinfo.value.rule is rule
    assert excinfo.value.index == len(rejected) - 1


def test_a_failed_batch_changes_nothing() -> None:
    before = version()
    with pytest.raises(InvalidOp) as excinfo:
        apply_edit_ops(
            before, [rewrite(), rewrite("s2.e1.b2", op_id="o2")], facts=FACTS, run_id=RUN
        )
    assert excinfo.value.index == 1
    assert before == version()


def test_no_edit_op_can_write_a_locked_field() -> None:
    # Invariant 2: the schema has no way to write fields (names, titles, companies, dates...).
    assert "fields" not in EditOp.model_fields


def test_tailoring_never_deletes() -> None:
    ops = [
        rewrite(),
        op(op_id="o2", op="hide", node_id="s2.e2"),
        op(op_id="o3", op="move", node_id="s2.e2.b1", parent_id="s2.e1"),
        op(op_id="o4", op="rewrite_skills_row", node_id="s4.r1", items=[]),
        op(op_id="o5", op="add_bullet", parent_id="s3.e1", text="New", cites={"text": ["F3"]}),
    ]
    before = {n.id for n in walk(version().tree.root)}
    after = {n.id for n in walk(run(*ops).tree.root)}
    assert before <= after


def test_applied_version_and_change_records() -> None:
    v = run(
        rewrite(),
        op(
            op_id="o2",
            op="add_bullet",
            parent_id="s2.e1",
            after_id="s2.e1.b1",
            text="Shipped X",
            cites={"text": ["F2"]},
        ),
        op(op_id="o3", op="suggest", suggestion={"type": "section_order", "order": ["s3", "s2"]}),
    )
    assert (v.version, v.parent_version, v.created_by, v.run_id) == (1, 0, "tailor", RUN)
    ix = index(v.tree)
    rewritten = ix.nodes["s2.e1.b1"]
    assert [r.text for r in rewritten.runs] == ["Built 12 REST APIs"]
    assert (rewritten.origin, rewritten.evidence) == ("tailor", ["F1"])
    added = ix.nodes["n_test1"]
    assert (added.origin, added.evidence, ix.preceding_sibling("n_test1")) == (
        "tailor",
        ["F2"],
        "s2.e1.b1",
    )
    assert [(c.op_id, c.node_id, c.status) for c in v.changes] == [
        ("o1", "s2.e1.b1", "pending"),
        ("o2", "n_test1", "pending"),
        ("o3", None, "pending"),
    ]
    assert v.changes[0].before == {
        "runs": [{"text": "Built REST APIs", "bold": False, "italic": False, "url": None}],
        "origin": "upload",
        "evidence": [],
    }
    assert [c.kind for c in v.tree.root.children] == [c.kind for c in version().tree.root.children]


def test_bold_markers_follow_the_document_convention() -> None:
    assert [r.model_dump() for r in text_to_runs("Cut **p95** latency", bold_keywords=False)] == [
        {"text": "Cut p95 latency", "bold": False, "italic": False, "url": None}
    ]
    runs = text_to_runs("Cut **p95** latency", bold_keywords=True)
    assert [(r.text, r.bold) for r in runs] == [("Cut ", False), ("p95", True), (" latency", False)]


def test_hidden_bullet_rewrite_and_ops_against_earlier_ops_in_the_batch() -> None:
    # Ops are checked against the tree as earlier ops left it: a moved bullet can be rewritten.
    v = run(
        op(op="move", node_id="s2.e2.b1", parent_id="s2.e1"),
        rewrite("s2.e2.b1", op_id="o2", cites={"text": ["F2"]}),
    )
    assert index(v.tree).parent["s2.e2.b1"] == "s2.e1"
