"""Request-scoped dependencies: settings, a database connection, storage."""

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from psycopg import AsyncConnection

from shortlist.api.auth import settings_dep
from shortlist.config import ConfigError, Settings
from shortlist.store.storage import LocalStorage, Storage, SupabaseStorage


async def db(
    settings: Annotated[Settings, Depends(settings_dep)],
) -> AsyncIterator[AsyncConnection]:
    """One connection per request, autocommit; routes open transactions where they write."""
    conn = await AsyncConnection.connect(settings.require_database_url(), autocommit=True)
    try:
        yield conn
    finally:
        await conn.close()


def make_storage(settings: Settings) -> Storage:
    if settings.storage_backend == "local":
        secret = settings.require_jwt_secret().encode()
        return LocalStorage(settings.storage_local_dir, secret)
    if not settings.supabase_url or settings.supabase_service_role_key is None:
        raise ConfigError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are needed for storage")
    return SupabaseStorage(
        settings.supabase_url, settings.supabase_service_role_key.get_secret_value()
    )


def storage_dep(request: Request, settings: Annotated[Settings, Depends(settings_dep)]) -> Storage:
    cached = getattr(request.app.state, "storage", None)
    if cached is None:
        cached = make_storage(settings)
        request.app.state.storage = cached
    return cached


Db = Annotated[AsyncConnection, Depends(db)]
StorageDep = Annotated[Storage, Depends(storage_dep)]
SettingsDep = Annotated[Settings, Depends(settings_dep)]
