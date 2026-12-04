"""Fitting the tailored document to the original's page count (M3-T9)."""

import uuid

from shortlist.docmodel.models import DocumentVersion, EditOp
from shortlist.docmodel.tree import walk
from shortlist.llm.fake import FakeModelPort
from shortlist.llm.port import RunCtx
from shortlist.tailor.edits import EditsOutput, SupportOutput, SupportResult, start_document
from shortlist.tailor.fit import fit, hide_candidates
from shortlist.tailor.types import ClaimItem
from tests.aio import sync
from tests.unit.test_tailor_edits import FACTS, GOOD, REQS, base

RUN = uuid.uuid4()
ITEMS = [ClaimItem(requirement_id="q_1", state="met", match="direct", fact_ids=["f_1"],
                   rationale="r")]  # fmt: skip
SHORTER = "Built a REST API with FastAPI and PostgreSQL storing learning management data"


def verdict(ok: bool) -> SupportOutput:
    return SupportOutput(results=[SupportResult(op_id="e1", supported=ok)])


def ctx() -> RunCtx:
    return RunCtx(run_id=RUN, resume_id=uuid.uuid4(), user_id=uuid.uuid4())


def counter(pages: list[int]):  # type: ignore[no-untyped-def]
    seen: list[DocumentVersion] = []

    async def count(version: DocumentVersion) -> int:
        seen.append(version)
        return pages[min(len(seen), len(pages)) - 1]

    count.seen = seen  # type: ignore[attr-defined]
    return count


def run_fit(port: FakeModelPort, count, target: int | None = 1):  # type: ignore[no-untyped-def]
    start = start_document(base(), RUN)
    return sync(fit)(port, start, [GOOD], REQS, ITEMS, list(FACTS.values()), target=target,
                     count=count, run_id=RUN, run=ctx())  # fmt: skip


def text_of(version: DocumentVersion, node_id: str) -> str:
    return "".join(r.text for r in next(n for n in walk(version.tree.root) if n.id == node_id).runs)


def test_a_document_that_fits_is_left_alone() -> None:
    port = FakeModelPort([])
    got = run_fit(port, counter([1]))
    assert (got.pages, got.hidden, got.tightened, got.over) == (1, 0, 0, 0)
    assert port.calls == []
    assert [o.op_id for o in got.applied] == ["e1"]


def test_without_a_compiler_or_a_target_nothing_is_counted() -> None:
    assert run_fit(FakeModelPort([]), None).pages is None
    assert run_fit(FakeModelPort([]), counter([1]), target=None).pages is None


def test_one_tighten_pass_can_bring_it_back() -> None:
    tighter = EditOp(op_id="t1", op="rewrite_bullet", node_id="s2.e1.b1", text=SHORTER,
                     cites={"text": ["f_1"]}, reason="shorter")  # fmt: skip
    port = FakeModelPort([EditsOutput(ops=[tighter]),
                          verdict(True)])  # fmt: skip
    got = run_fit(port, counter([2, 1]))
    assert (got.pages, got.tightened, got.hidden) == (1, 1, 0)
    assert text_of(got.version, "s2.e1.b1") == SHORTER
    assert [c.op_id for c in got.version.changes] == ["e1"]  # still one change, now shorter


def test_a_tighten_the_verifier_rejects_is_not_used() -> None:
    tighter = EditOp(op_id="t1", op="rewrite_bullet", node_id="s2.e1.b1", text=SHORTER,
                     cites={"text": ["f_1"]}, reason="shorter")  # fmt: skip
    port = FakeModelPort([EditsOutput(ops=[tighter]),
                          verdict(False)])  # fmt: skip
    got = run_fit(port, counter([2, 2]))
    assert got.tightened == 0
    assert text_of(got.version, "s2.e1.b1").startswith("Built a REST API with FastAPI")


def test_still_over_hides_low_value_bullets_but_never_what_a_met_claim_rests_on() -> None:
    port = FakeModelPort([EditsOutput(ops=[])])
    got = run_fit(port, counter([2, 2, 2]))
    assert (got.hidden, got.over) == (6, 1)
    hidden = [n.id for n in walk(got.version.tree.root) if n.hidden]
    assert len(hidden) == 6
    assert "s2.e1.b1" not in hidden  # f_1's bullet, which a met must-have rests on
    for entry in (n for n in walk(got.version.tree.root) if n.kind == "entry"):
        bullets = [c for c in entry.children if c.kind == "bullet"]
        assert not bullets or any(not b.hidden for b in bullets)  # an entry never loses them all
    assert all(c.status == "pending" for c in got.version.changes)  # the user can reject each


def test_hide_candidates_are_the_oldest_first_and_spare_the_first_bullet() -> None:
    order = hide_candidates(base().tree, ITEMS, FACTS, set())
    assert "s2.e1.b1" not in order  # protected
    assert "s2.e3.b1" not in order  # the first bullet of an entry
    assert order.index("s3.e2.b4") < order.index("s2.e2.b2")  # later in the document goes first


def test_a_version_that_will_not_compile_loses_its_edits_not_the_users_text() -> None:
    calls = {"n": 0}

    async def count(version: DocumentVersion) -> int:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("latex error")
        return 1

    got = run_fit(FakeModelPort([]), count)
    assert got.applied == []
    assert got.version.version == 0
    assert text_of(got.version, "s2.e1.b1").startswith("Developed a REST API")
