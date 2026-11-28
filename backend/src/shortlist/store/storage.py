"""Object storage (docs/DATA_MODEL.md → Storage). The production backend is Supabase Storage
(M1-T10); `LocalStorage` keeps the same bucket/path layout on disk for development and tests.

Paths are always built by the server from ids, never accepted from a client
(docs/SECURITY.md); `object_path` still validates every segment.
"""

import hashlib
import hmac
import re
import shutil
import time
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID, uuid4

import httpx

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

    def __init__(self, root: Path, secret: bytes = b"dev-only") -> None:
        self.root = root
        self.secret = secret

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
        """A link to the dev-only file route (`api/routes/devfiles.py`), signed and expiring."""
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

    def delete_prefix(self, bucket: Bucket, prefix: str) -> None:
        object_path(*prefix.split("/"))
        listing = self._check(
            self.client.post(
                f"{self.base}/object/list/{bucket}",
                json={"prefix": prefix, "limit": 1000}, headers=self.headers,
            ),
            "listing",
        ).json()  # fmt: skip
        names = [f"{prefix}/{item['name']}" for item in listing if isinstance(item, dict)]
        if names:
            self._check(
                self.client.request(
                    "DELETE", f"{self.base}/object/{bucket}", json={"prefixes": names},
                    headers=self.headers,
                ),
                "delete",
            )  # fmt: skip
