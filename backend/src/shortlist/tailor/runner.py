"""Running a tailor request as jobs (M3-T6; REVISED.md §6: no LangGraph, two phases).

- **plan** (job `tailor`, phase `plan`): load the base document and the facts (extracting them once
  per resume), read the JD, build the claim map, guard it, rank the cards. The cards, requirements
  and claim map are saved on the run. With cards the run waits (`awaiting_cards`) and a
  `resume_cards` job is scheduled for the card timeout; without, it goes straight to writing.
- **write** (job `tailor`, phase `write`): apply the answers (a skip means "do not claim"), then
  write, verify and apply the edits (M3-T7..T10).

Every model call goes through `ModelPort` with the run's budget. A model failure fails the run
loudly with a code and a message, refunds the quota and leaves the document untouched. Nothing
here writes LaTeX or page text.
"""

import json
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from psycopg import AsyncConnection
from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError

from shortlist.docmodel.models import ContentTree, DocumentVersion
from shortlist.llm.budget import Budget
from shortlist.llm.errors import LLMError
from shortlist.llm.port import ModelPort, RunCtx
from shortlist.logs import get_logger
from shortlist.rendering import queue_compile
from shortlist.store import jobs
from shortlist.store.events import add_event
from shortlist.store.repos import documents, resumes
from shortlist.store.repos import tailor as repo
from shortlist.tailor.ats import ats_score
from shortlist.tailor.card_wording import word_cards
from shortlist.tailor.claim_map import (
    Guarded,
    SavedAnswer,
    apply_answers,
    build_cards,
    card_nodes,
    claim_map,
    skill_key,
)
from shortlist.tailor.edits import tailor_edits
from shortlist.tailor.facts import (
    answer_fact,
    answer_fits_key,
    card_anchor,
    extract_context_facts,
    extract_resume_facts,
)
from shortlist.tailor.fit import PageCounter, fit
from shortlist.tailor.jd import JdTooLong, analyze_jd
from shortlist.tailor.mirror import with_gains
from shortlist.tailor.picker import (
    anchor as tick_anchor,
)
from shortlist.tailor.picker import (
    apply_picks,
    keyword_card,
    options,
    ticked,
    with_picker,
)
from shortlist.tailor.role import (
    MISMATCH_MESSAGE,
    RoleDecision,
    decide,
    headline_op,
    role_match,
)
from shortlist.tailor.summary import coverage, gap_note
from shortlist.tailor.types import Card, CardType, ClaimItem, Fact, Requirement

log = get_logger(__name__)

CARD_TIMEOUT_S = 600  # DECISIONS.md O-10: a card waits this long, then it is skipped
RUN_FACT_PREFIX = "x"  # ids of facts that belong to one run (context and answers)


class RunFailed(Exception):
    """A run that can't go on: `code` and `message` reach the user (API.md error codes)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _fact(row: dict[str, Any]) -> Fact:
    return Fact.model_validate(row)


async def _stage(conn: AsyncConnection, run: repo.Run, stage: str) -> None:
    await repo.update_run(conn, run.user_id, run.id, status="running", stage=stage)
    await add_event(conn, user_id=run.user_id, run_id=run.id, type="stage",
                    payload={"stage": stage, "status": "running"})  # fmt: skip


async def fail_run(conn: AsyncConnection, run: repo.Run, code: str, message: str) -> None:
    """Fail the run (idempotent), refund the quota and tell the user. Never leaves a half result."""
    async with conn.transaction():
        changed = await repo.update_run(
            conn, run.user_id, run.id, from_status=("queued", "running", "awaiting_cards"),
            status="failed", error={"code": code, "message": message},
        )  # fmt: skip
        if changed:
            await repo.refund_quota(conn, run.user_id)
            await add_event(conn, user_id=run.user_id, run_id=run.id, type="failed",
                            payload={"error": {"code": code, "message": message}})  # fmt: skip


def saved_answers(rows: list[dict[str, Any]], resume_id: UUID | None = None) -> list[SavedAnswer]:
    """The user's saved answers for a run. A skill answer is about the person, so it carries over;
    a metric or ownership answer is about one bullet of one resume, so it stays with that resume."""
    out: list[SavedAnswer] = []
    for r in rows:
        key, value = str(r["key"]), r["value"]
        if key.startswith(("metric:", "own:")) and key.split(":", 2)[1] != str(resume_id):
            continue
        is_no = key.startswith("skill:") and value is False  # a saved no still blocks a claim
        if value is not None and not is_no and not answer_fits_key(key, value):
            continue  # a wrong-typed value is not an answer
        out.append(SavedAnswer(key, value, r["question"]))
    return out


def _answer_card(a: SavedAnswer) -> Card:
    """A card shaped like the question that was asked, to build the answer's fact from."""
    node = a.key.split(":", 2)[2] if a.key.startswith(("metric:", "own:")) else None
    kind: CardType  # from the key: a typed note on a metric card is still a metric answer
    if a.key.startswith("metric:"):
        kind = "number"
    elif a.key.startswith("own:"):
        kind = "short_text"
    else:
        kind = "yes_no"
    return Card(
        id="saved", type=kind, question=a.question or a.key, why="", key=a.key, node_id=node
    )


def answers_to_facts(
    answers: list[SavedAnswer], *, prefix: str, start: int = 1,
    answer_ids: dict[str, str] | None = None,
) -> list[Fact]:  # fmt: skip
    """A fact for every answer that is a real yes, number or text (a no or a skip makes none)."""
    out: list[Fact] = []
    for a in answers:
        fact = answer_fact(
            _answer_card(a), a.value, fact_id=f"{prefix}{start + len(out)}",
            answer_id=(answer_ids or {}).get(a.key, "00000000-0000-0000-0000-000000000000"),
        )  # fmt: skip
        if fact is not None:
            out.append(fact)
    return out


def role_json(role: RoleDecision | None) -> dict[str, JsonValue] | None:
    """What the studio shows about the role check: a warning when the job is another field."""
    if role is None:
        return None
    return {"relation": role.relation, "posting_title": role.posting_title, "action": role.action}


def ats_json(
    tree: ContentTree, reqs: list[Requirement], title: str | None = None
) -> dict[str, JsonValue]:
    out: dict[str, JsonValue] = ats_score(tree, reqs, title).model_dump(mode="json")
    return out


async def run_plan(conn: AsyncConnection, port: ModelPort, *, user_id: UUID, run_id: UUID) -> None:
    run = await repo.get_run(conn, user_id, run_id)
    if run is None or run.status not in ("queued", "running"):
        return  # gone, or already past this phase (a retried job)
    try:
        await _plan(conn, port, run)
    except LLMError as exc:
        log.warning("plan.failed", code=exc.code, run_id=str(run_id))
        await fail_run(conn, run, exc.code, "the model service couldn't finish this run")
    except JdTooLong:
        await fail_run(conn, run, "text_too_long", "the job description is too long")
    except RunFailed as exc:
        await fail_run(conn, run, exc.code, exc.message)


async def _base_version(conn: AsyncConnection, run: repo.Run) -> DocumentVersion:
    resume = await resumes.get(conn, run.user_id, run.resume_id)
    if resume is None or resume.base_document_id is None:
        raise RunFailed("not_ready", "the resume isn't ready to tailor yet")
    stored = await documents.get(conn, run.user_id, resume.base_document_id)
    if stored is None:
        raise RunFailed("not_ready", "the resume isn't ready to tailor yet")
    return stored.version


async def _plan(conn: AsyncConnection, port: ModelPort, run: repo.Run) -> None:
    base = await _base_version(conn, run)
    budget = Budget.tailor()
    ctx = RunCtx(run_id=run.id, resume_id=run.resume_id, user_id=run.user_id, budget=budget)
    await _stage(conn, run, "facts")
    rows = await repo.list_facts(conn, run.user_id, run.resume_id, None)
    if rows:
        facts = [_fact(r) for r in rows]
    else:
        facts = (await extract_resume_facts(port, base.tree, run=ctx)).facts
        async with conn.transaction():
            await repo.replace_facts(conn, run.user_id, run.resume_id, None,
                                     [f.model_dump(mode="json") for f in facts])  # fmt: skip
    prefix = f"{RUN_FACT_PREFIX}{run.id.hex[:6]}_"
    run_facts: list[Fact] = []
    if run.context_text and run.context_text.strip():
        got = await extract_context_facts(port, run.context_text, first_id=1, run=ctx)
        run_facts += [
            f.model_copy(update={"id": f"{prefix}{n}"}) for n, f in enumerate(got.facts, 1)
        ]
    saved = saved_answers(await repo.list_answers(conn, run.user_id), run.resume_id)
    run_facts += answers_to_facts(saved, prefix=f"{prefix}a", start=1)
    async with conn.transaction():
        await repo.replace_facts(conn, run.user_id, run.resume_id, run.id,
                                 [f.model_dump(mode="json") for f in run_facts])  # fmt: skip
    all_facts = [*facts, *run_facts]
    await _stage(conn, run, "requirements")
    reqs = await analyze_jd(port, run.jd_text, run=ctx)
    # The resume's ATS match before tailoring, shown while the run goes on (D-85).
    await repo.update_run(conn, run.user_id, run.id,
                          coverage={"ats": {"before": ats_json(base.tree, reqs)}})  # fmt: skip
    await _stage(conn, run, "claims")
    guarded = await claim_map(port, reqs, all_facts, saved, run=ctx)
    # Is this resume for the posting's job, and may its headline take the posting's title (D-87)
    matched = await role_match(port, run.jd_text, base.tree, run=ctx)
    role = decide(matched, run.jd_text, base.tree, reqs, guarded.items)
    log.info("tailor.role", run_id=str(run.id), relation=role.relation, action=role.action,
             must_met=role.must_met, must_total=role.must_total)  # fmt: skip
    if role.action == "mismatch":
        await fail_run(conn, run, "role_mismatch", MISMATCH_MESSAGE)
        return
    await repo.update_run(conn, run.user_id, run.id, coverage={"ats": {
        "before": ats_json(base.tree, reqs, role.posting_title)}})  # fmt: skip
    cards = build_cards(reqs, all_facts, guarded, saved, resume_id=str(run.resume_id),
                        bullets=card_nodes(base.tree))  # fmt: skip
    cards = await word_cards(port, cards, run=ctx)
    cards = with_gains(cards, reqs, base.tree, role.posting_title)  # what a yes adds (D-86)
    # The keyword picker (D-88): one card to tick every posting term the page doesn't show.
    picker = keyword_card(options(reqs, guarded.items, saved, base.tree, role.posting_title))
    cards = with_picker(cards, picker)
    payload: dict[str, JsonValue] = {"user_id": str(run.user_id), "run_id": str(run.id)}
    async with conn.transaction():
        await repo.update_run(
            conn, run.user_id, run.id,
            requirements=[r.model_dump(mode="json") for r in reqs],
            claim_map={"items": [i.model_dump(mode="json") for i in guarded.items],
                       "relevance": guarded.relevance, "role": role.model_dump(mode="json")},
            cards=[c.model_dump(mode="json") for c in cards], cost_usd=budget.cost_usd,
        )  # fmt: skip
        if cards:
            await repo.update_run(conn, run.user_id, run.id, status="awaiting_cards",
                                  stage="cards")  # fmt: skip
            await add_event(conn, user_id=run.user_id, run_id=run.id, type="cards",
                            payload={"count": len(cards)})  # fmt: skip
            await jobs.enqueue(conn, "resume_cards", payload,
                               run_after=timedelta(seconds=CARD_TIMEOUT_S))  # fmt: skip
        else:
            await repo.update_run(conn, run.user_id, run.id, status="running", stage="writing")
            await jobs.enqueue(conn, "tailor", {**payload, "phase": "write"})


async def timeout_cards(conn: AsyncConnection, *, user_id: UUID, run_id: UUID) -> None:
    """The card wait ran out: every card is skipped (a skip means "do not claim") and the run goes
    on. A run that was answered meanwhile is left alone."""
    run = await repo.get_run(conn, user_id, run_id)
    if run is None:
        return
    async with conn.transaction():
        moved = await repo.update_run(
            conn, user_id, run_id, from_status=("awaiting_cards",), status="running",
            stage="writing", answers={"skipped": True, "values": {}},
        )  # fmt: skip
        if moved:
            payload: dict[str, JsonValue] = {
                "user_id": str(user_id),
                "run_id": str(run_id),
                "phase": "write",
            }
            await jobs.enqueue(conn, "tailor", payload)


def card_values(run: repo.Run) -> dict[str, Any]:
    """The answer to each card of the run by card id (`None` for a skip or a missing answer)."""
    cards = run.cards or []
    given: dict[str, Any] = {}
    raw = run.answers or {}
    if isinstance(raw, dict):
        given = raw.get("values") or {}
    return {c["id"]: given.get(c["id"]) for c in cards}


async def apply_card_answers(
    conn: AsyncConnection, run: repo.Run, requirements: list[Requirement], items: list[ClaimItem]
) -> list[ClaimItem]:
    """Store the answers (saved for later runs, and as facts for this one) and settle the items."""
    cards = {c["key"]: Card.model_validate(c) for c in (run.cards or [])}
    values = card_values(run)
    by_id = {c["id"]: c["key"] for c in (run.cards or [])}
    answers: dict[str, SavedAnswer] = {}
    answer_facts: dict[str, str] = {}
    prefix = f"{RUN_FACT_PREFIX}{run.id.hex[:6]}_k"
    new_facts: list[Fact] = []
    picked: dict[str, str] = {}  # ticked picker term -> its fact id (D-88)
    async with conn.transaction():
        for card_id, value in values.items():
            key = by_id[card_id]
            card = cards[key]
            if card.type == "keywords":
                for term in ticked(card, value):
                    saved_id = await repo.upsert_answer(
                        conn, user_id=run.user_id, key=skill_key(term), question=tick_anchor(term),
                        value=True, run_id=run.id,
                    )  # fmt: skip
                    tick = Fact(
                        id=f"{prefix}{len(new_facts) + 1}", kind="skill_use",
                        text=f"{tick_anchor(term)} yes", source="answer", answer_id=str(saved_id),
                        skills=[term],
                    )  # fmt: skip
                    new_facts.append(tick)
                    picked[term.lower()] = tick.id
                continue
            anchor = card_anchor(card)  # code-chosen words, never the model's wording
            answers[key] = SavedAnswer(key, value, anchor)
            saved_id = await repo.upsert_answer(
                conn, user_id=run.user_id, key=key, question=anchor, value=value,
                run_id=run.id,
            )  # fmt: skip
            fact = answer_fact(card, value, fact_id=f"{prefix}{len(new_facts) + 1}",
                               answer_id=str(saved_id))  # fmt: skip
            if fact is not None:
                new_facts.append(fact)
                answer_facts[key] = fact.id
        await repo.replace_facts(conn, run.user_id, run.resume_id, run.id,
                                 [f.model_dump(mode="json") for f in new_facts])  # fmt: skip
    settled = apply_picks(requirements, apply_answers(requirements, items, answers, answer_facts),
                          picked)  # fmt: skip
    await repo.update_run(
        conn, run.user_id, run.id,
        claim_map={"items": [i.model_dump(mode="json") for i in settled],
                   "relevance": (run.claim_map or {}).get("relevance", {}),
                   "role": (run.claim_map or {}).get("role")},
    )  # fmt: skip
    return settled


async def _write(
    conn: AsyncConnection, port: ModelPort, run: repo.Run, reqs: list[Requirement],
    items: list[ClaimItem], count: PageCounter | None,
) -> None:  # fmt: skip
    """Write, verify and apply the edits, store the tailored document and finish the run."""
    base = await _base_version(conn, run)
    budget = Budget.tailor()
    ctx = RunCtx(run_id=run.id, resume_id=run.resume_id, user_id=run.user_id, budget=budget)
    await _stage(conn, run, "writing")
    rows = await repo.list_facts(conn, run.user_id, run.resume_id, None)
    rows += await repo.list_facts(conn, run.user_id, run.resume_id, run.id)
    facts = [_fact(r) for r in rows]
    raw_role = (run.claim_map or {}).get("role")
    role = RoleDecision.model_validate(raw_role) if raw_role else None
    title = role.posting_title if role else None
    by_id = {f.id: f for f in facts}
    headline = headline_op(role, items, reqs, by_id) if role else None
    edited = await tailor_edits(port, base, reqs, items, facts, run_id=run.id, run=ctx,
                                headline=headline)  # fmt: skip
    resume = await resumes.get(conn, run.user_id, run.resume_id)
    fitted = await fit(
        port, edited.start, edited.kept, reqs, items, facts,
        target=resume.page_count if resume else None, count=count, run_id=run.id, run=ctx,
    )  # fmt: skip
    cards = [Card.model_validate(c) for c in (run.cards or [])]
    note = gap_note(reqs, items, cards, card_values(run))
    async with conn.transaction():
        await documents.create(conn, user_id=run.user_id, document_id=edited.start.document_id,
                               resume_id=run.resume_id, kind="tailored", run_id=run.id)  # fmt: skip
        await documents.add_version(conn, run.user_id, edited.start)
        if fitted.version.version > 0:
            await documents.add_version(conn, run.user_id, fitted.version)
        await queue_compile(conn, run.user_id, fitted.version)
        finished = await repo.update_run(
            conn, run.user_id, run.id, from_status=("running",), status="done", stage="done",
            document_id=edited.start.document_id,
            coverage=coverage(reqs, items, fitted) | {"ats": {
                "before": ats_json(base.tree, reqs, title),
                "after": ats_json(fitted.version.tree, reqs, title),
            }, "role": role_json(role)},
            gap_note=note,
            cost_usd=run.cost_usd + budget.cost_usd, finished_at=datetime.now(UTC),
        )  # fmt: skip
        if not finished:  # failed or finished meanwhile: keep nothing from this attempt
            raise RunFailed("internal", "the run changed while it was being written")
        await add_event(conn, user_id=run.user_id, run_id=run.id, type="done",
                        payload={"document_id": str(edited.start.document_id)})  # fmt: skip


async def run_write(
    conn: AsyncConnection, port: ModelPort, *, user_id: UUID, run_id: UUID,
    count: PageCounter | None = None,
) -> None:  # fmt: skip
    """Apply the answers, then write, verify and apply the edits. The edit stages arrive in
    M3-T7..T10; until then a run that reaches here ends `failed` rather than pretend."""
    run = await repo.get_run(conn, user_id, run_id)
    if run is None or run.status != "running":
        return
    try:
        reqs = [Requirement.model_validate(r) for r in (run.requirements or [])]
        items = [ClaimItem.model_validate(i) for i in (run.claim_map or {}).get("items", [])]
        items = await apply_card_answers(conn, run, reqs, items)
        await _write(conn, port, run, reqs, items, count)
    except (RunFailed, ValidationError, json.JSONDecodeError) as exc:
        code = exc.code if isinstance(exc, RunFailed) else "internal"
        await fail_run(
            conn, run, code, exc.message if isinstance(exc, RunFailed) else "invalid run state"
        )
    except LLMError as exc:
        await fail_run(conn, run, exc.code, "the model service couldn't finish this run")


class TailorPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: UUID
    run_id: UUID
    phase: Literal["plan", "write"] = "plan"


class CardsPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    user_id: UUID
    run_id: UUID


async def handle_job(
    conn: AsyncConnection, job: jobs.Job, port: ModelPort | None, count: PageCounter | None = None
) -> None:  # fmt: skip
    """Run one claimed `tailor` or `resume_cards` job and settle it. A transient error retries the
    job; when the retries are used up the run fails loudly (never hangs)."""
    target: CardsPayload | TailorPayload
    try:
        if job.kind == "resume_cards":
            cards = CardsPayload.model_validate(job.payload)
            await timeout_cards(conn, user_id=cards.user_id, run_id=cards.run_id)
            target = cards
        else:
            target = payload = TailorPayload.model_validate(job.payload)
            if port is None:
                run = await repo.get_run(conn, payload.user_id, payload.run_id)
                if run is not None:
                    await fail_run(conn, run, "model_unavailable", "the model service isn't set up")
            elif payload.phase == "plan":
                await run_plan(conn, port, user_id=payload.user_id, run_id=payload.run_id)
            else:
                await run_write(
                    conn, port, user_id=payload.user_id, run_id=payload.run_id, count=count
                )
    except ValidationError:
        async with conn.transaction():
            await jobs.fail(conn, job, "invalid_payload", retry=False)
        return
    except Exception as exc:  # noqa: BLE001 - retry, then fail the run; never crash the loop
        async with conn.transaction():
            status = await jobs.fail(conn, job, f"transient:{type(exc).__name__}", retry=True)
        log.warning("tailor.retry", error=type(exc).__name__, status=status)
        if status == "failed":
            run = await repo.get_run(conn, job_user(job), job_run(job))
            if run is not None:
                await fail_run(conn, run, "internal", "this run couldn't be completed")
        return
    async with conn.transaction():
        await jobs.complete(conn, job)
    log.info("tailor.job_done", kind=job.kind, run_id=str(target.run_id))


def job_user(job: jobs.Job) -> UUID:
    return UUID(str(job.payload["user_id"])) if isinstance(job.payload, dict) else UUID(int=0)


def job_run(job: jobs.Job) -> UUID:
    return UUID(str(job.payload["run_id"])) if isinstance(job.payload, dict) else UUID(int=0)


__all__ = [
    "CARD_TIMEOUT_S",
    "Guarded",
    "handle_job",
    "run_plan",
    "run_write",
    "skill_key",
    "timeout_cards",
]
