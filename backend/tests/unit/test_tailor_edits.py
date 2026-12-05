"""The write stage (M3-T7, T8): what the model proposes is vetted by code before anything lands."""

import uuid

from shortlist.docmodel.models import DocumentVersion, EditOp
from shortlist.docmodel.tree import walk
from shortlist.llm.fake import FakeModelPort
from shortlist.llm.port import RunCtx
from shortlist.tailor import checks
from shortlist.tailor.edits import (
    EditsOutput,
    SupportOutput,
    SupportResult,
    render_claims,
    render_document,
    tailor_edits,
    vet,
)
from shortlist.tailor.types import ClaimItem, Fact, Requirement
from tests import jakes_sample
from tests.aio import sync

RUN = uuid.uuid4()
FASTAPI = (
    "Developed a REST API using FastAPI and PostgreSQL to store data from "
    "learning management systems"
)


def fact(
    fid: str, text: str, node: str, skills: list[str] | None = None,
    numbers: list[str] | None = None,
) -> Fact:  # fmt: skip
    return Fact.model_validate(
        {"id": fid, "kind": "achievement", "text": text, "source": "resume", "node_id": node,
         "skills": skills or [], "numbers": numbers or []}
    )  # fmt: skip


PRINTERS = "Maintain upkeep of computers, classroom equipment, and 200 printers across campus"
FACTS = {
    "f_1": fact("f_1", FASTAPI, "s2.e1.b1", ["FastAPI", "PostgreSQL"]),
    "f_2": fact("f_2", PRINTERS, "s2.e2.b3", numbers=["200"]),
}
REQS = [
    Requirement.model_validate(
        {"id": "q_1", "text": "FastAPI", "priority": "must", "kind": "skill",
         "terms": ["FastAPI"], "skills": ["FastAPI"]}
    )
]  # fmt: skip


def base() -> DocumentVersion:
    return DocumentVersion(
        document_id=uuid.uuid4(), resume_id=uuid.uuid4(), kind="base", version=0,
        parent_version=None, tree=jakes_sample.tree(), style=jakes_sample.style(),
        created_by="ingest",
    )  # fmt: skip


def rewrite(op_id: str, node: str, text: str, cites: list[str]) -> EditOp:
    return EditOp(op_id=op_id, op="rewrite_bullet", node_id=node, text=text,
                  cites={"text": cites}, reason="matches the posting")  # fmt: skip


GOOD = rewrite("e1", "s2.e1.b1", "Built a REST API with FastAPI and PostgreSQL that stores data "
               "from learning management systems", ["f_1"])  # fmt: skip


# ---------------------------------------------------------------------------- checks


def test_numbers_may_be_the_same_or_rounded_down_but_never_inflated() -> None:
    cited = [FACTS["f_2"]]
    assert checks.number_problem("Maintained 200 printers", cited) is None
    assert checks.number_problem("Maintained 500 printers", cited)
    assert checks.number_problem("Maintained 2,000 printers", cited)
    assert checks.number_problem("Maintained 200 printers in 2 labs", cited)  # a new number


def test_a_technology_must_be_shown_by_a_cited_fact() -> None:
    vocab = checks.vocabulary(FACTS, ["Kubernetes"])
    cited = [FACTS["f_1"]]
    assert checks.skill_problem("Built an API with FastAPI", cited, vocab) is None
    assert checks.skill_problem("Built an API on Kubernetes", cited, vocab)


def test_dates_and_other_employers_are_not_invented() -> None:
    tree = base().tree
    cited = [FACTS["f_1"]]
    assert checks.drift_problem("Built an API in 2021", cited, tree, "s2.e1") is not None
    assert checks.drift_problem("Built an API", cited, tree, "s2.e1") is None


def test_placeholders_fail_the_writing_rules() -> None:
    assert checks.writing_problem("Cut costs by [X%]")
    assert checks.writing_problem("Built an API for 3 teams") is None


# ---------------------------------------------------------------------------- vetting


def test_a_supported_rewrite_stands() -> None:
    kept, dropped = vet([GOOD], base().tree, FACTS, REQS)
    assert [o.op_id for o in kept] == ["e1"]
    assert dropped == []


def test_each_unsafe_op_is_dropped_for_its_reason() -> None:
    ops = [
        rewrite("a", "s2.e1.b1", "Built an API with FastAPI and Kubernetes", ["f_1"]),
        rewrite("b", "s2.e2.b3", "Maintained 500 printers across campus", ["f_2"]),
        rewrite("c", "s2.e1.b1", "Built an API with FastAPI", ["f_9"]),
        EditOp(op_id="d", op="rewrite_bullet", node_id="s2.e1.b1", text="Built an API",
               cites={}, reason="x"),
        EditOp(op_id="e", op="hide", node_id="s2.e1.b1", reason="x"),
        EditOp(op_id="f", op="rewrite_skills_row", node_id="s4.r2", items=["React"],
               cites={}, reason="x"),
    ]  # fmt: skip
    kept, dropped = vet(ops, base().tree, FACTS, REQS)
    assert kept == []
    assert dict(dropped) == {"a": "skill", "b": "number", "c": "unknown_fact", "d": "no_cite",
                             "e": "not_allowed", "f": "no_change"}  # fmt: skip


def test_a_new_skill_in_a_row_needs_a_fact_that_shows_it() -> None:
    row = ["React", "Node.js", "Flask", "JUnit", "WordPress", "Material-UI", "FastAPI"]

    def row_op(op_id: str, new: str) -> EditOp:
        return EditOp(op_id=op_id, op="rewrite_skills_row", node_id="s4.r2", items=[*row, new],
                      cites={new: ["f_1"]}, reason="x")  # fmt: skip

    shown, unshown = row_op("g", "PostgreSQL"), row_op("h", "Kubernetes")
    kept, dropped = vet([shown, unshown], base().tree, FACTS, REQS)
    assert [o.op_id for o in kept] == ["g"]
    assert dict(dropped) == {"h": "skill"}


# ---------------------------------------------------------------------------- the whole stage


def edited(ops: list[EditOp], support: list[SupportResult]) -> object:
    port = FakeModelPort([EditsOutput(ops=ops), SupportOutput(results=support)])
    items = [ClaimItem(requirement_id="q_1", state="met", match="direct", fact_ids=["f_1"],
                       rationale="r")]  # fmt: skip
    ctx = RunCtx(run_id=RUN, resume_id=uuid.uuid4(), user_id=uuid.uuid4())
    result = sync(tailor_edits)(port, base(), REQS, items, list(FACTS.values()),
                                run_id=RUN, run=ctx)  # fmt: skip
    assert [c.role for c in port.calls] == ["write", "verify"]
    return result


def test_a_good_edit_becomes_a_pending_change_and_nothing_locked_moves() -> None:
    result = edited([GOOD], [SupportResult(op_id="e1", supported=True)])
    version = result.version  # type: ignore[attr-defined]
    assert (version.version, version.parent_version, version.kind) == (1, 0, "tailored")
    assert [(c.op_id, c.status) for c in version.changes] == [("e1", "pending")]
    before = {n.id: n.fields for n in walk(base().tree.root)}
    after = {n.id: n.fields for n in walk(version.tree.root)}
    assert before == after  # names, titles, companies, dates: untouched
    text = next(n for n in walk(version.tree.root) if n.id == "s2.e1.b1").runs[0].text
    assert text.startswith("Built a REST API")


def test_an_unsupported_edit_leaves_the_original_text() -> None:
    result = edited([GOOD], [SupportResult(op_id="e1", supported=False)])
    version = result.version  # type: ignore[attr-defined]
    assert result.dropped == {"unsupported": 1}  # type: ignore[attr-defined]
    assert (version.version, version.changes) == (0, [])
    text = next(n for n in walk(version.tree.root) if n.id == "s2.e1.b1").runs[0].text
    assert text == FASTAPI


def test_the_writer_sees_only_met_claims_and_visible_nodes() -> None:
    items = [
        ClaimItem(requirement_id="q_1", state="gap", match="none", rationale="r"),
    ]
    assert "none" in render_claims(REQS, items, FACTS)
    assert "[s2.e1.b1] bullet:" in render_document(base().tree)


def test_a_side_project_yes_cannot_be_written_under_a_job() -> None:
    yes = Fact.model_validate({"id": "x_1", "kind": "skill_use", "source": "answer",
                               "text": "Have you used Kubernetes, even in a side project? yes",
                               "skills": ["Kubernetes"]})  # fmt: skip
    facts = {**FACTS, "x_1": yes}
    add = EditOp(op_id="a", op="add_bullet", parent_id="s2.e1", reason="x",
                 text="Deployed services on Kubernetes",
                 cites={"text": ["x_1"]})  # fmt: skip
    mixed = rewrite("b", "s2.e1.b1", "Built a FastAPI API on Kubernetes", ["f_1", "x_1"])
    elsewhere = rewrite("c", "s2.e2.b3", "Maintained 200 printers with FastAPI", ["f_1"])
    kept, dropped = vet([add, mixed, elsewhere], base().tree, facts, REQS)
    assert kept == []
    assert dict(dropped) == {"a": "unanchored", "b": "unanchored", "c": "unanchored"}


def test_an_answer_about_one_bullet_stays_on_that_bullet() -> None:
    answer = Fact.model_validate({"id": "x_2", "kind": "metric", "source": "answer",
                                  "node_id": "s2.e1.b1", "numbers": ["40%"],
                                  "text": f'About "{FASTAPI}": 40%'})  # fmt: skip
    facts = {**FACTS, "x_2": answer}
    here = rewrite("a", "s2.e1.b1", "Developed a REST API using FastAPI and PostgreSQL that cut "
                   "load times by 40%", ["f_1", "x_2"])  # fmt: skip
    sibling = rewrite("b", "s2.e1.b2", "Cut the report load times by 40%", ["x_2"])
    added = EditOp(op_id="c", op="add_bullet", parent_id="s2.e1", reason="x",
                   text="Cut load times by 40%", cites={"text": ["x_2"]})  # fmt: skip
    kept, dropped = vet([here, sibling, added], base().tree, facts, REQS)
    assert [k.op_id for k in kept] == ["a"]
    assert dict(dropped) == {"b": "unanchored", "c": "unanchored"}


def test_a_skills_row_that_forgets_items_is_repaired_never_shortened() -> None:
    op = EditOp(op_id="r", op="rewrite_skills_row", node_id="s4.r2", items=["PostgreSQL", "React"],
                cites={"PostgreSQL": ["f_1"], "React": ["f_1"]}, reason="x")  # fmt: skip
    kept, dropped = vet([op], base().tree, FACTS, REQS)
    assert dropped == []
    items = kept[0].items or []
    assert items[:2] == ["PostgreSQL", "React"]
    assert {"Node.js", "Flask", "JUnit", "WordPress", "Material-UI", "FastAPI"} <= set(items)
    assert kept[0].cites == {"PostgreSQL": ["f_1"]}  # only what it adds is cited


def test_an_edit_that_only_drops_a_full_stop_is_no_change() -> None:
    same = rewrite("s", "s2.e1.b1", FASTAPI + ".", ["f_1"])
    kept, dropped = vet([same], base().tree, FACTS, REQS)
    assert kept == []
    assert dict(dropped) == {"s": "no_change"}
