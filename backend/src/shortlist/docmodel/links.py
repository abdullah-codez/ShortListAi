"""Which link targets the user may set (DOCUMENT_MODEL.md → Studio operations). The same policy
as `adapters/escape.href_target` (D-39): http, https, mailto and tel, or no scheme at all (a bare
address becomes https, a bare email mailto). `docmodel` can't import adapters, so a test keeps
the two in step."""

import re

ALLOWED_SCHEMES = frozenset({"http", "https", "mailto", "tel"})
_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]*):")
_HOST_PORT = re.compile(r"^[^/:]+\.[^/:]+:\d+(?:[/?#]|$)")  # "example.com:8080/x" has no scheme


def link_problem(url: str) -> str | None:
    """Why `url` can't be a link, or None when it can."""
    raw = url.strip()
    if not raw:
        return "a link needs an address"
    match = _SCHEME.match(raw)
    if match and not _HOST_PORT.match(raw):
        scheme = match.group(1).lower()
        if scheme not in ALLOWED_SCHEMES:
            return f"links must be web, email or phone links, not {scheme}:"
        rest = raw[match.end() :]
        if not rest.strip("/ "):
            return "a link needs an address"
    return None
