"""`/v1/profile/answers` (API.md → Profile): the answers saved from cards, which the user can see,
change and delete. A deleted answer stops being a fact in future runs."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import BaseModel, ConfigDict

from shortlist.api.auth import CurrentUser
from shortlist.api.deps import Db
from shortlist.api.errors import ApiError
from shortlist.store.repos import tailor as repo

router = APIRouter(prefix="/v1/profile/answers", tags=["profile"])


class AnswerPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    value: str | float | bool | None


@router.get("")
async def list_answers(user: CurrentUser, conn: Db) -> list[dict[str, Any]]:
    return [
        {"id": str(r["id"]), "key": r["key"], "question": r["question"], "value": r["value"],
         "created_at": r["created_at"].isoformat(),
         "run_id": str(r["run_id"]) if r["run_id"] else None}
        for r in await repo.list_answers(conn, user)
    ]  # fmt: skip


@router.patch("/{answer_id}")
async def patch_answer(
    answer_id: UUID, body: AnswerPatch, user: CurrentUser, conn: Db
) -> dict[str, str]:  # fmt: skip
    if not await repo.update_answer(conn, user, answer_id, body.value):
        raise ApiError(404, "not_found", "no such answer")
    return {"status": "ok"}


@router.delete("/{answer_id}", status_code=204)
async def delete_answer(answer_id: UUID, user: CurrentUser, conn: Db) -> Response:
    if not await repo.delete_answer(conn, user, answer_id):
        raise ApiError(404, "not_found", "no such answer")
    return Response(status_code=204)
