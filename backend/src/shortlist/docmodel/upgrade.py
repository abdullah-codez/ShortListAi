"""Stored-version upgrades (DOCUMENT_MODEL.md: bump `schema_version` and add an upgrader here).

Stored JSON is upgraded step by step to `CURRENT_SCHEMA_VERSION` before validation. There is
only version 1 so far, so there are no steps yet.
"""

from collections.abc import Callable

from pydantic import JsonValue

from shortlist.docmodel.models import DocumentVersion

CURRENT_SCHEMA_VERSION = 1
# from_version -> function returning the data at from_version + 1
UPGRADERS: dict[int, Callable[[dict[str, JsonValue]], dict[str, JsonValue]]] = {}


class UnknownSchemaVersion(ValueError):
    """The data is newer than this code, or has no upgrade path."""


def upgrade(data: dict[str, JsonValue]) -> DocumentVersion:
    version = data.get("schema_version", 1)
    if not isinstance(version, int) or version > CURRENT_SCHEMA_VERSION or version < 1:
        raise UnknownSchemaVersion(f"schema_version {version!r} is not supported")
    while version < CURRENT_SCHEMA_VERSION:
        step = UPGRADERS.get(version)
        if step is None:
            raise UnknownSchemaVersion(f"no upgrader from schema_version {version}")
        data = step(data)
        version += 1
    return DocumentVersion.model_validate(data)
