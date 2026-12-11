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
ORDER = ["s1", "s2", "s3", "s4", "s5"]  # every section of the fixture


def add(parent: str = "s2.e1", cite: str = "F2", **kw: Any) -> EditOp:
    return op(op="add_bullet", parent_id=parent, text="New", cites={"text": [cite]}, **kw)


def move(node: str, parent: str, after: str | None = None, **kw: Any) -> EditOp:
    return op(op="move", node_id=node, parent_id=parent, after_id=after, **kw)


# (rule, allowed ops, rejected ops). Each row is one allow and one reject case for that rule.
def headline(node_id: str = "c2", **kw: Any) -> EditOp:
    base: dict[str, Any] = {"op": "rewrite_headline", "node_id": node_id,
                            "text": "Data Scientist", "cites": {"text": ["F1"]}}  # fmt: skip
    return op(**{**base, **kw})


CASES: list[tuple[Rule, list[EditOp], list[EditOp]]] = [
    # D-87: only the header's own text line, never an email or an entry
    (Rule.HEADLINE_TARGET, [headline()], [headline("c1")]),
    (Rule.HEADLINE_TARGET, [headline()], [headline("s2.e1")]),  # never an entry's job title
    (
        Rule.DUPLICATE_OP_ID,
        [rewrite(), rewrite("s2.e1.b3", op_id="o2", cites={"text": ["F4"]})],
        [rewrite(), rewrite("s2.e1.b3", cites={"text": ["F4"]})],
    ),
    # One op per node and aspect: a second rewrite of the same bullet is refused (D-50).
    (
        Rule.DUPLICATE_TARGET,
        [rewrite(), move("s2.e1.b1", "s2.e1", "s2.e1.b3", op_id="o2")],
        [rewrite(), rewrite(op_id="o2", text="Built 13 REST APIs")],
    ),
    (Rule.UNKNOWN_NODE, [rewrite()], [rewrite("nope")]),
    (Rule.WRONG_ARGS, [rewrite()], [rewrite(items=["x"])]),
    (
        Rule.WRONG_ARGS,
        [op(op="suggest", suggestion={"type": "other", "note": "Add a link"})],
        [op(op="suggest", suggestion={"type": "other", "note": "x"}, cites={"text": ["F1"]})],
    ),
    (Rule.NO_REASON, [rewrite()], [rewrite(reason="   ")]),
    (Rule.PINNED, [rewrite()], [rewrite("s2.e1.b2")]),
    (Rule.PINNED, [move("s2.e1.b1", "s2.e1", "s2.e1.b3")], [move("s2.e1.b2", "s2.e1")]),
    (
        Rule.PINNED,
        [op(op="hide", node_id="s2.e2")],
        [op(op="hide", node_id="s2.e1")],
    ),  # holds a pin
    (Rule.PINNED, [move("s2.e2", "s2")], [move("s2.e1", "s2", "s2.e2")]),  # entry holding a pin
    (Rule.CITES_TEXT, [rewrite()], [rewrite(cites={})]),
    (Rule.CITES_UNKNOWN, [rewrite()], [rewrite(cites={"text": ["F99"]})]),
    (Rule.CITES_UNKNOWN, [rewrite()], [rewrite(cites={"text": ["F9"]})]),  # quotes a missing node
    # A claim is built only from its own job's facts (or context facts) (D-50).
    (Rule.CITES_OTHER_ENTRY, [add("s2.e2", "F2")], [add("s2.e2", "F1")]),
    (
        Rule.CITES_OTHER_ENTRY,
        [rewrite("s2.e2.b1", cites={"text": ["F3"]})],
        [rewrite("s2.e2.b1", cites={"text": ["F1"]})],
    ),
    (Rule.TEXT_LENGTH, [rewrite(text="x" * 300)], [rewrite(text="x" * 301)]),
    (Rule.TEXT_LENGTH, [rewrite()], [rewrite(text="   ")]),
    (Rule.TEXT_LENGTH, [rewrite(text="**Built** APIs")], [rewrite(text="**  **")]),
    (
        Rule.TEXT_LENGTH,
        [op(op="rewrite_summary", node_id="s1.p1", text="x" * 600, cites={"text": ["F2"]})],
        [op(op="rewrite_summary", node_id="s1.p1", text="x" * 601, cites={"text": ["F2"]})],
    ),
    (Rule.REWRITE_TARGET, [rewrite()], [rewrite("s1.p1")]),
    (Rule.ADD_PARENT, [add("s2.e1")], [add("s2")]),
    # F4 only backs a hidden bullet, so it's free; F1 backs the visible "Built REST APIs".
    (Rule.ADD_DUPLICATE_BASIS, [add("s2.e1", "F4")], [add("s2.e1", "F1")]),
    (
        Rule.AFTER_NOT_SIBLING,
        [add("s2.e1", after_id="s2.e1.b1")],
        [add("s2.e1", after_id="s2.e2.b1")],
    ),
    (Rule.MOVE_TARGET, [move("s2.e1.b1", "s2.e1", "s2.e1.b3")], [move("s3", "doc", "header")]),
    # Tailoring only reorders: a bullet within its entry, an entry within its section (D-50).
    (Rule.MOVE_SCOPE, [move("s2.e1.b1", "s2.e1", "s2.e1.b3")], [move("s2.e2.b1", "s2.e1")]),
    (Rule.MOVE_SCOPE, [move("s2.e2", "s2")], [move("s2.e2", "s5")]),
    (Rule.MOVE_SCOPE, [move("s3.e1.b1", "s3.e1")], [move("s2.e2.b1", "s2")]),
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
        Rule.TECH_TARGET,
        [op(op="rewrite_tech", node_id="s2.e1", items=["Python"])],
        [op(op="rewrite_tech", node_id="s2.e2", items=["Python"], cites={"Python": ["F2"]})],
    ),  # no list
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
        [op(op="rewrite_tech", node_id="s2.e1", items=[" python "])],  # same item
        [op(op="rewrite_tech", node_id="s2.e1", items=["Python", "Rust"])],
    ),
    (
        Rule.ITEMS_SHAPE,
        [op(op="rewrite_skills_row", node_id="s4.r1", items=["SQL"])],
        [op(op="rewrite_skills_row", node_id="s4.r1", items=[])],
    ),
    (
        Rule.ITEMS_SHAPE,
        [op(op="rewrite_skills_row", node_id="s4.r1", items=["SQL", "Python"])],
        [op(op="rewrite_skills_row", node_id="s4.r1", items=["SQL", "sql"])],
    ),
    (
        Rule.ITEMS_SHAPE,
        [op(op="rewrite_skills_row", node_id="s4.r1", items=["SQL"])],
        [op(op="rewrite_skills_row", node_id="s4.r1", items=["x" * 61], cites={"x" * 61: ["F2"]})],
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
        [op(op="suggest", suggestion={"type": "section_order", "order": ORDER[::-1]})],
        [op(op="suggest", suggestion={"type": "section_order", "order": ["s3", "s2"]})],
    ),
    (
        Rule.SUGGEST_SHAPE,
        [
            op(
                op="suggest",
                suggestion={"type": "add_section", "section_type": "awards", "title": "Awards"},
            )
        ],
        [
            op(
                op="suggest",
                suggestion={
                    "type": "add_section",
                    "section_type": "awards",
                    "title": "Awards",
                    "body": "Won the Turing Award",
                },
            )
        ],
    ),
    (
        Rule.SUGGEST_SHAPE,
        [op(op="suggest", suggestion={"type": "other", "note": "Add a portfolio link"})],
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
        move("s2.e1.b1", "s2.e1", "s2.e1.b3", op_id="o3"),
        op(op_id="o4", op="rewrite_skills_row", node_id="s4.r1", items=["SQL"]),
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
        op(op_id="o3", op="suggest", suggestion={"type": "section_order", "order": ORDER[::-1]}),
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
        "runs": [
            {
                "text": "Built REST APIs",
                "bold": False,
                "italic": False,
                "underline": False,
                "color": None,
                "url": None,
            }
        ],
        "origin": "upload",
        "evidence": [],
    }
    assert [c.kind for c in v.tree.root.children] == [c.kind for c in version().tree.root.children]


def test_bold_markers_follow_the_document_convention() -> None:
    assert [r.model_dump() for r in text_to_runs("Cut **p95** latency", bold_keywords=False)] == [
        {
            "text": "Cut p95 latency",
            "bold": False,
            "italic": False,
            "underline": False,
            "color": None,
            "url": None,
        }
    ]
    runs = text_to_runs("Cut **p95** latency", bold_keywords=True)
    assert [(r.text, r.bold) for r in runs] == [("Cut ", False), ("p95", True), (" latency", False)]


def test_hidden_bullet_rewrite_and_ops_against_earlier_ops_in_the_batch() -> None:
    # Ops are checked against the tree as earlier ops left it: a moved bullet can be rewritten,
    # since position and text are different aspects.
    v = run(move("s2.e1.b1", "s2.e1", "s2.e1.b3"), rewrite(op_id="o2"))
    assert [c.id for c in index(v.tree).nodes["s2.e1"].children] == [
        "s2.e1.b2",
        "s2.e1.b3",
        "s2.e1.b1",
    ]


def test_pending_changes_from_an_earlier_run_block_a_second_change() -> None:
    first = run(rewrite())
    with pytest.raises(InvalidOp) as excinfo:
        apply_edit_ops(first, [rewrite(op_id="o2", text="Again")], facts=FACTS, run_id=RUN)
    assert excinfo.value.rule is Rule.DUPLICATE_TARGET


def test_text_never_holds_control_characters() -> None:
    with pytest.raises(InvalidOp) as excinfo:
        run(rewrite(text="Built" + chr(0) + "APIs"))
    assert excinfo.value.rule is Rule.INVALID_RESULT


def test_tech_lists_only_take_facts_from_their_own_entry() -> None:
    tech = {"op": "rewrite_tech", "node_id": "s2.e1", "items": ["Python", "Kubernetes"]}
    run(op(**tech, cites={"Kubernetes": ["F4"]}))  # F4 quotes a bullet in s2.e1
    run(op(**tech, cites={"Kubernetes": ["F2"]}))  # context fact
    with pytest.raises(InvalidOp) as excinfo:
        run(op(**tech, cites={"Kubernetes": ["F5"]}))  # F5 quotes a bullet in s2.e2
    assert excinfo.value.rule is Rule.CITES_OTHER_ENTRY


def test_add_then_rewrite_in_one_batch_is_refused() -> None:
    with pytest.raises(InvalidOp) as excinfo:
        run(add("s2.e1", "F2"), rewrite("n_test1", op_id="o2", cites={"text": ["F1"]}))
    assert excinfo.value.rule is Rule.DUPLICATE_TARGET


@pytest.mark.parametrize(
    "bad",
    [
        rewrite(cites={"text": ["F1"], "extra": ["F2"]}),
        op(op="hide", node_id="s2.e2", cites={"text": ["F2"]}),
        op(op="rewrite_skills_row", node_id="s4.r1", items=["SQL"], cites={"Python": ["F2"]}),
    ],
)
def test_stray_cite_keys_are_refused(bad: EditOp) -> None:
    with pytest.raises(InvalidOp) as excinfo:
        run(bad)
    assert excinfo.value.rule is Rule.WRONG_ARGS


def test_suggest_with_a_non_string_section_type_is_a_shape_error() -> None:
    bad = op(op="suggest", suggestion={"type": "add_section", "section_type": ["x"], "title": "T"})
    with pytest.raises(InvalidOp) as excinfo:
        run(bad)
    assert excinfo.value.rule is Rule.SUGGEST_SHAPE


def test_section_level_bullets_only_back_claims_in_their_own_section() -> None:
    from tests.docmodel_fixtures import version as make

    data = make().model_dump(mode="json")
    custom = {
        "id": "s6",
        "kind": "section",
        "fields": {"title": "Volunteering", "type": "custom"},
        "children": [{"id": "s6.b1", "kind": "bullet", "runs": [{"text": "Ran a club"}]}],
    }
    data["tree"]["root"]["children"].append(custom)
    base = make(tree=data["tree"])
    facts = {**FACTS, "F6": "s6.b1"}
    with pytest.raises(InvalidOp) as excinfo:
        apply_edit_ops(base, [add("s2.e1", "F6")], facts=facts, run_id=RUN)
    assert excinfo.value.rule is Rule.CITES_OTHER_ENTRY


def test_custom_paragraphs_and_skills_rows_are_not_job_evidence_where_they_shouldnt_be() -> None:
    from tests.docmodel_fixtures import version as make

    data = make().model_dump(mode="json")
    custom = {
        "id": "s6",
        "kind": "section",
        "fields": {"title": "Volunteering", "type": "custom"},
        "children": [{"id": "s6.p1", "kind": "paragraph", "runs": [{"text": "Ran a club"}]}],
    }
    data["tree"]["root"]["children"].append(custom)
    base = make(tree=data["tree"])
    facts = {**FACTS, "F7": "s6.p1", "F8": "s4.r1", "F10": "s1.p1"}
    with pytest.raises(InvalidOp) as excinfo:  # a custom section's paragraph isn't a summary
        apply_edit_ops(base, [add("s2.e1", "F7")], facts=facts, run_id=RUN)
    assert excinfo.value.rule is Rule.CITES_OTHER_ENTRY
    apply_edit_ops(base, [add("s2.e1", "F10")], facts=facts, run_id=RUN)  # summary is fine
    apply_edit_ops(base, [add("s2.e1", "F8")], facts=facts, run_id=RUN)  # skills row backs a bullet
    tech = op(op="rewrite_tech", node_id="s2.e1", items=["Python", "SQL"], cites={"SQL": ["F8"]})
    with pytest.raises(InvalidOp) as excinfo:  # but "I know SQL" isn't "used SQL in this job"
        apply_edit_ops(base, [tech], facts=facts, run_id=RUN)
    assert excinfo.value.rule is Rule.CITES_OTHER_ENTRY


def test_a_headline_rewrite_is_pending_and_rejecting_it_restores_the_title() -> None:
    from pydantic import TypeAdapter

    from shortlist.docmodel.apply import apply_studio_ops
    from shortlist.docmodel.models import StudioOp

    tailored = run(headline())
    node = index(tailored.tree).nodes["c2"]
    assert node.fields == {"type": "text", "text": "Data Scientist"}
    [change] = tailored.changes
    assert (change.op, change.before, change.status) == (
        "rewrite_headline", {"text": "Data Analyst"}, "pending")  # fmt: skip
    reject = TypeAdapter(StudioOp).validate_python({"op": "reject_change", "op_id": "o1"})
    back = apply_studio_ops(tailored, [reject])
    assert index(back.tree).nodes["c2"].fields["text"] == "Data Analyst"
