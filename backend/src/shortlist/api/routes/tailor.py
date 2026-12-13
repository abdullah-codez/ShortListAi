"""`/v1/tailor-runs` (API.md → Tailor runs). The API only records the request, the quota charge and
the user's answers, and queues jobs; the models run in the job worker (D-34)."""

from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, JsonValue

from shortlist.answer_shape import SHORT_TEXT_MAX, metric_number_ok, note_ok
from shortlist.api.auth import CurrentUser
from shortlist.api.deps import Db, SettingsDep
from shortlist.api.errors import ApiError
from shortlist.store import jobs
from shortlist.store.repos import resumes
from shortlist.store.repos import tailor as repo

router = APIRouter(prefix="/v1/tailor-runs", tags=["tailor"])


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resume_id: UUID
    jd_text: Annotated[str, Field(min_length=20)]
    context_text: str | None = None


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    card_id: str
    # null: the card was skipped; a list: the terms ticked in the keyword picker (D-88)
    value: str | float | bool | list[str] | None


class AnswersRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answers: Annotated[list[AnswerIn], Field(max_length=20)]


def _run_json(run: repo.Run) -> dict[str, Any]:
    # The ATS match (D-85) rides in the coverage column: `before` once the JD is read, `after`
    # when the run is done. The API shows it as its own field.
    stored = dict(run.coverage or {})
    ats = stored.pop("ats", None)
    role = stored.pop("role", None)
    return {
        "run_id": str(run.id), "status": run.status, "stage": run.stage,
        "document_id": str(run.document_id) if run.document_id else None,
        "coverage": stored or None, "ats": ats, "role": role, "gap_note": run.gap_note,
        "error": run.error,
        "cost_usd": run.cost_usd,
    }  # fmt: skip


async def _run(conn: Any, user: UUID, run_id: UUID) -> repo.Run:
    run = await repo.get_run(conn, user, run_id)
    if run is None:
        raise ApiError(404, "not_found", "no such run")
    return run


@router.post("", status_code=201)
async def create_run(
    body: RunRequest, user: CurrentUser, conn: Db, settings: SettingsDep
) -> dict[str, str]:  # fmt: skip
    if len(body.jd_text) > settings.jd_max_chars:
        raise ApiError(400, "text_too_long", "the job description is too long")
    if body.context_text and len(body.context_text) > settings.context_max_chars:
        raise ApiError(400, "text_too_long", "the context text is too long")
    resume = await resumes.get(conn, user, body.resume_id)
    if resume is None:
        raise ApiError(404, "not_found", "no such resume")
    if resume.status != "ready" or resume.base_document_id is None:
        raise ApiError(409, "not_ready", "the resume isn't ready to tailor yet")
    run_id = uuid4()
    async with conn.transaction():  # the charge, the run and the job stand or fall together
        if not await repo.charge_quota(conn, user, settings.daily_tailor_runs_per_user):
            raise ApiError(429, "quota_exceeded", "you've used today's tailoring runs")
        await repo.create_run(conn, user_id=user, run_id=run_id, resume_id=body.resume_id,
                              jd_text=body.jd_text, context_text=body.context_text)  # fmt: skip
        await jobs.enqueue(conn, "tailor", {"user_id": str(user), "run_id": str(run_id),
                                            "phase": "plan"})  # fmt: skip
    return {"run_id": str(run_id)}


@router.get("/{run_id}")
async def get_run(run_id: UUID, user: CurrentUser, conn: Db) -> dict[str, Any]:
    return _run_json(await _run(conn, user, run_id))


@router.get("/{run_id}/cards")
async def get_cards(run_id: UUID, user: CurrentUser, conn: Db) -> dict[str, Any]:
    run = await _run(conn, user, run_id)
    if run.status != "awaiting_cards":
        raise ApiError(409, "not_ready", "this run isn't waiting for answers")
    return {"cards": run.cards or []}


@router.post("/{run_id}/cards", status_code=202)
async def answer_cards(
    run_id: UUID, body: AnswersRequest, user: CurrentUser, conn: Db
) -> dict[str, str]:  # fmt: skip
    run = await _run(conn, user, run_id)
    if run.status != "awaiting_cards":
        raise ApiError(409, "not_ready", "this run isn't waiting for answers")
    cards = {c["id"]: c for c in (run.cards or [])}
    values: dict[str, JsonValue] = {}
    for a in body.answers:
        card = cards.get(a.card_id)
        if card is None:
            raise ApiError(400, "invalid_input", f"no card {a.card_id!r} on this run")
        values[a.card_id] = _checked(card, a.value)
    async with conn.transaction():
        moved = await repo.update_run(
            conn, user, run_id, from_status=("awaiting_cards",), status="running",
            stage="writing", answers={"skipped": False, "values": values},
        )  # fmt: skip
        if not moved:  # answered or timed out a moment ago: don't queue the write twice
            raise ApiError(409, "not_ready", "this run isn't waiting for answers")
        await jobs.enqueue(conn, "tailor", {"user_id": str(user), "run_id": str(run_id),
                                            "phase": "write"})  # fmt: skip
    return {"status": "running"}


def _checked(card: dict[str, Any], value: str | float | bool | list[str] | None) -> JsonValue:
    """An answer of the card's type, or null (a skip)."""
    if value is None:
        return None
    kind = card["type"]
    if kind == "keywords":
        offered = {o["term"].lower(): o["term"] for o in card.get("options", [])}
        if not isinstance(value, list) or any(v.lower() not in offered for v in value):
            raise ApiError(400, "invalid_input", f"card {card['id']} takes terms it offered")
        return list(dict.fromkeys(offered[v.lower()] for v in value))
    if isinstance(value, list):
        raise ApiError(400, "invalid_input", f"card {card['id']} needs a {kind} answer")
    ok = (
        (kind == "yes_no" and (isinstance(value, bool) or note_ok(value)))
        or (kind == "number" and note_ok(value))
        or (kind == "number" and bool(card.get("unit")) and metric_number_ok(value))
        or (kind == "short_text" and isinstance(value, str) and len(value) <= SHORT_TEXT_MAX)
    )
    if not ok:
        raise ApiError(400, "invalid_input", f"card {card['id']} needs a {kind} answer")
    if isinstance(value, float) and value.is_integer():
        return int(value)  # 40, not 40.0
    return value
