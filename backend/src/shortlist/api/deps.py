"""Request-scoped dependencies: settings, a database connection, storage."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from psycopg import AsyncConnection

from shortlist.api.auth import settings_dep
from shortlist.config import Settings
from shortlist.store.storage import Storage, make_storage


async def db(
    settings: Annotated[Settings, Depends(settings_dep)],
) -> AsyncIterator[AsyncConnection]:
    """One connection per request, autocommit; routes open transactions where they write."""
    conn = await AsyncConnection.connect(settings.require_database_url(), autocommit=True)
    try:
        yield conn
    finally:
        await conn.close()


def storage_dep(request: Request, settings: Annotated[Settings, Depends(settings_dep)]) -> Storage:
    cached = getattr(request.app.state, "storage", None)
    if cached is None:
        cached = make_storage(settings)
        request.app.state.storage = cached
    return cached


Db = Annotated[AsyncConnection, Depends(db)]
StorageDep = Annotated[Storage, Depends(storage_dep)]
SettingsDep = Annotated[Settings, Depends(settings_dep)]
