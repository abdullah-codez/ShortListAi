"""Object storage (docs/DATA_MODEL.md → Storage). The production backend is Supabase Storage
(M1-T10); `LocalStorage` keeps the same bucket/path layout on disk for development and tests.

Paths are always built by the server from ids, never accepted from a client
(docs/SECURITY.md); `object_path` still validates every segment.
"""

import hashlib
import hmac
import os
import re
import shutil
import time
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID, uuid4

import httpx

from shortlist.config import ConfigError, Settings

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


def review_page_path(user_id: UUID, resume_id: UUID, n: int) -> str:
    """The review screen's picture of the upload's page `n` (1-based): `outputs/{user}/{resume}/
    review/original-{n}.png`."""
    return object_path(str(user_id), str(resume_id), "review", f"original-{n}.png")


SIGNED_URL_S = 600  # DATA_MODEL.md → Storage: signed URLs live 10 minutes


def upload_path(user_id: UUID, resume_id: UUID) -> str:
    """`uploads/{user_id}/{resume_id}/original.pdf` (DATA_MODEL.md)."""
    return object_path(str(user_id), str(resume_id), "original.pdf")


class Storage(Protocol):
    def put(self, bucket: Bucket, path: str, data: bytes, content_type: str) -> None: ...

    def get(self, bucket: Bucket, path: str) -> bytes: ...

    def signed_url(self, bucket: Bucket, path: str, expires_s: int = SIGNED_URL_S) -> str: ...

    def delete_prefix(self, bucket: Bucket, prefix: str) -> None: ...


class LocalStorage:
    """Files under `root/<bucket>/<path>`, for development and tests."""

    def __init__(self, root: Path, secret: bytes | None = None) -> None:
        self.root = root
        self.secret = secret if secret is not None else os.urandom(32)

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

    def signed_url(self, bucket: Bucket, path: str, expires_s: int = SIGNED_URL_S) -> str:
        """A signed, expiring link to the dev-only `GET /v1/dev/files` (`api/routes/misc.py`)."""
        self._target(bucket, path)
        expires = int(time.time()) + expires_s
        sig = self.sign(bucket, path, expires)
        return f"/v1/dev/files/{bucket}/{path}?expires={expires}&sig={sig}"

    def sign(self, bucket: str, path: str, expires: int) -> str:
        message = f"{bucket}/{path}:{expires}".encode()
        return hmac.new(self.secret, message, hashlib.sha256).hexdigest()

    def verify(self, bucket: str, path: str, expires: int, sig: str) -> bool:
        good = hmac.compare_digest(self.sign(bucket, path, expires), sig)
        return good and expires >= time.time()

    def delete_prefix(self, bucket: Bucket, prefix: str) -> None:
        object_path(*prefix.split("/"))
        target = (self.root / bucket).joinpath(*prefix.split("/"))
        if target.resolve().is_relative_to((self.root / bucket).resolve()) and target.exists():
            shutil.rmtree(target)


class SupabaseStorage:
    """Supabase Storage over its REST API with the service-role key (D-61). Both buckets are
    private; clients only ever get signed URLs. Synchronous: callers run it in a thread."""

    def __init__(self, url: str, service_key: str, *, client: httpx.Client | None = None) -> None:
        self.base = url.rstrip("/") + "/storage/v1"
        self.client = client or httpx.Client(timeout=30)
        self.headers = {"Authorization": f"Bearer {service_key}", "apikey": service_key}

    def _check(self, response: httpx.Response, what: str) -> httpx.Response:
        if response.status_code >= 400:
            raise StorageError(f"storage {what} failed ({response.status_code})")
        return response

    def put(self, bucket: Bucket, path: str, data: bytes, content_type: str) -> None:
        object_path(*path.split("/"))
        headers = {**self.headers, "Content-Type": content_type, "x-upsert": "true"}
        self._check(
            self.client.post(f"{self.base}/object/{bucket}/{path}", content=data, headers=headers),
            "upload",
        )

    def get(self, bucket: Bucket, path: str) -> bytes:
        object_path(*path.split("/"))
        response = self.client.get(f"{self.base}/object/{bucket}/{path}", headers=self.headers)
        return self._check(response, "download").content

    def signed_url(self, bucket: Bucket, path: str, expires_s: int = SIGNED_URL_S) -> str:
        object_path(*path.split("/"))
        response = self._check(
            self.client.post(
                f"{self.base}/object/sign/{bucket}/{path}",
                json={"expiresIn": expires_s}, headers=self.headers,
            ),
            "signing",
        )  # fmt: skip
        signed = response.json().get("signedURL")
        if not isinstance(signed, str):
            raise StorageError("storage signing returned no URL")
        return self.base + signed

    LIST_PAGE = 1000

    def _objects(self, bucket: Bucket, prefix: str) -> list[str]:
        """Every object under `prefix`, at any depth. The list endpoint returns one level, with
        folders as entries whose `id` is null, a page at a time."""
        found: list[str] = []
        offset = 0
        while True:
            listing = self._check(
                self.client.post(
                    f"{self.base}/object/list/{bucket}",
                    json={"prefix": prefix, "limit": self.LIST_PAGE, "offset": offset},
                    headers=self.headers,
                ),
                "listing",
            ).json()  # fmt: skip
            items = [i for i in listing if isinstance(i, dict) and isinstance(i.get("name"), str)]
            for item in items:
                path = f"{prefix}/{item['name']}"
                if item.get("id") is None:
                    found.extend(self._objects(bucket, path))  # a folder
                else:
                    found.append(path)
            if len(listing) < self.LIST_PAGE:
                return found
            offset += self.LIST_PAGE

    def delete_prefix(self, bucket: Bucket, prefix: str) -> None:
        """Delete every object under `prefix` (a resume's upload and page images, a document's
        versions). Nested folders included (SECURITY.md → Delete endpoints)."""
        object_path(*prefix.split("/"))
        names = self._objects(bucket, prefix)
        for start in range(0, len(names), self.LIST_PAGE):
            self._check(
                self.client.request(
                    "DELETE", f"{self.base}/object/{bucket}",
                    json={"prefixes": names[start : start + self.LIST_PAGE]}, headers=self.headers,
                ),
                "delete",
            )  # fmt: skip


def make_storage(settings: Settings) -> Storage:
    """The configured backend (`STORAGE_BACKEND`)."""
    if settings.storage_backend == "local":
        # The dev link key is derived from (never equal to) the JWT secret, so the API's links
        # survive a restart; without one, a per-process random key (only the API signs links).
        jwt_secret = settings.supabase_jwt_secret
        key = (
            hmac.new(jwt_secret.get_secret_value().encode(), b"dev-files", hashlib.sha256).digest()
            if jwt_secret is not None else os.urandom(32)
        )  # fmt: skip
        return LocalStorage(settings.storage_local_dir, key)
    if not settings.supabase_url or settings.supabase_service_role_key is None:
        raise ConfigError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are needed for storage")
    return SupabaseStorage(
        settings.supabase_url, settings.supabase_service_role_key.get_secret_value()
    )
