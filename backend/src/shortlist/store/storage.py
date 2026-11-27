"""Object storage (docs/DATA_MODEL.md → Storage). The production backend is Supabase Storage
(M1-T10); `LocalStorage` keeps the same bucket/path layout on disk for development and tests.

Paths are always built by the server from ids, never accepted from a client
(docs/SECURITY.md); `object_path` still validates every segment.
"""

import re
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID, uuid4

Bucket = Literal["uploads", "outputs"]
_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-]*$")


class StorageError(ValueError):
    """A bad object path, or a failed storage operation."""


def object_path(*segments: str) -> str:
    for segment in segments:
        if not _SEGMENT.match(segment) or segment in (".", ".."):
            raise StorageError(f"bad storage path segment {segment!r}")
    return "/".join(segments)


def output_prefix(user_id: UUID, document_id: UUID, version: int) -> str:
    """`outputs/{user_id}/{document_id}/v{version}` (DATA_MODEL.md)."""
    return object_path(str(user_id), str(document_id), f"v{version}")


class Storage(Protocol):
    def put(self, bucket: Bucket, path: str, data: bytes, content_type: str) -> None: ...

    def get(self, bucket: Bucket, path: str) -> bytes: ...


class LocalStorage:
    """Files under `root/<bucket>/<path>`, for development and tests."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def _target(self, bucket: Bucket, path: str) -> Path:
        object_path(*path.split("/"))
        target = (self.root / bucket).joinpath(*path.split("/"))
        if not target.resolve().is_relative_to((self.root / bucket).resolve()):
            raise StorageError(f"path escapes the bucket: {path!r}")
        return target

    def put(self, bucket: Bucket, path: str, data: bytes, content_type: str) -> None:
        target = self._target(bucket, path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(f"{target.name}.{uuid4().hex}.part")  # one per writer
        tmp.write_bytes(data)
        tmp.replace(target)  # readers never see a half-written file

    def get(self, bucket: Bucket, path: str) -> bytes:
        try:
            return self._target(bucket, path).read_bytes()
        except FileNotFoundError as exc:
            raise StorageError(f"no object {bucket}/{path}") from exc
