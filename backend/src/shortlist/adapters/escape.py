# Ported from v1 backend/renderer/latex_escaper.py@v1-final
"""LaTeX escaping for template adapters (docs/DOCUMENT_MODEL.md → Rendering contract).

Ported from v1 `renderer/latex_escaper.py` with its fixes (docs/MIGRATION_FROM_V1.md):

- R1: a backslash renders as itself. v1 escaped backslashes last, through a sentinel. Here every
  special character is replaced in a single pass, so no replacement is ever escaped again.
- R2: link targets are built separately from display text. Display escaping (`\\textasciitilde{}`)
  inside `\\href{...}` ends up verbatim in the PDF link.
- C2: every piece of text and every URL goes through one of these functions.

Policy for link schemes is D-39.
"""

import re
from urllib.parse import quote

_TEXT_ESCAPES = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_TEXT_SPECIAL = re.compile("[" + re.escape("".join(_TEXT_ESCAPES)) + "]")

# Line and paragraph breaks become one space: a node renders on one line (DOCUMENT_MODEL.md,
# Rendering contract #1), and TeX counts a bare CR as a line, which would shift SyncTeX and
# error line numbers. Other control characters have catcode 15 and stop the compile, so they
# are refused loudly; ingest must normalise them on purpose.
_BREAKS = "".join(map(chr, (0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x85, 0x2028, 0x2029)))
_BREAK_RUN = re.compile("[" + re.escape(_BREAKS) + "]+")
# Lone surrogates (U+D800-U+DFFF, from broken ToUnicode maps) can't even be encoded as UTF-8.
_CONTROLS = "".join(map(chr, (*range(0x20), 0x7F, *range(0x80, 0xA0), *range(0xD800, 0xE000))))
_CONTROL = re.compile("[" + re.escape(_CONTROLS) + "]")

# Characters left as-is in a link target. Everything else is percent-encoded, including the
# TeX-active `{ } ^ $ \` and spaces. `%` is kept so existing escapes survive; `~` is never
# encoded by `quote`, and hyperref passes it through literally (v1's PDF probe).
_URL_SAFE = "/:@!,;=+?.-%#&_*()'"
_MAILTO_SAFE = "@.+-_!*'%"
_MAILTO_QUERY_SAFE = _MAILTO_SAFE + "?=&"  # "?subject=Hi&cc=b@x.com" keeps its structure
_TEL_SAFE = "+-.();="  # RFC 3966 parameters: "tel:+1-555-0100;ext=22"
# hyperref turns these escapes back into the literal characters in the link target.
_TARGET_TEX_ESCAPES = {"%": r"\%", "#": r"\#", "&": r"\&", "_": r"\_"}
_TARGET_SPECIAL = re.compile("[" + re.escape("".join(_TARGET_TEX_ESCAPES)) + "]")

_SCHEME = re.compile(r"^([A-Za-z][A-Za-z0-9+.\-]*):")
_HOST_PORT = re.compile(r"^[^/:]+\.[^/:]+:\d+(?:[/?#]|$)")  # "example.com:8080/x" has no scheme
_DISPLAY_PREFIX = re.compile(r"^(?:(?:mailto|tel):|(?:https?://)?(?:www\.)?)", re.IGNORECASE)
# No `/ : ? # & =` on either side, so "x.com?ref=a@b.co" stays a web link.
_BARE_EMAIL = re.compile(r"^[^@\s/:?#&=]+@[^@\s/:?#&=]+\.[^@\s/:?#&=]+$")
LINK_SCHEMES = frozenset({"http", "https", "mailto", "tel"})


class UnrenderableText(ValueError):
    """Text holds a control character that LaTeX can't typeset. Ingest must normalise it."""


def escape_latex(text: str) -> str:
    """Escape plain text so it typesets literally, on one line."""
    text = _BREAK_RUN.sub(" ", text)
    bad = _CONTROL.search(text)
    if bad:
        raise UnrenderableText(f"control character U+{ord(bad.group()):04X} at index {bad.start()}")
    return _TEXT_SPECIAL.sub(lambda m: _TEXT_ESCAPES[m.group()], text)


def _target_escape(encoded: str) -> str:
    return _TARGET_SPECIAL.sub(lambda m: _TARGET_TEX_ESCAPES[m.group()], encoded)


def href_target(url: str) -> str | None:
    """The first argument of `\\href{...}{...}`, or None when the text must not be linked.

    http/https/mailto/tel URLs keep their scheme; a bare email address becomes `mailto:`; a URL
    with no scheme gets `https://`; any other scheme returns None (D-39, D-45).
    """
    raw = url.strip()
    if not raw:
        return None
    match = _SCHEME.match(raw)
    if match and not _HOST_PORT.match(raw):
        scheme = match.group(1).lower()
        if scheme not in LINK_SCHEMES:
            return None
        rest = raw[match.end() :]
        if scheme == "mailto":
            return mailto_target(rest)
        if scheme == "tel":
            number = rest.strip()
            return "tel:" + _target_escape(quote(number, safe=_TEL_SAFE)) if number else None
        if not rest.lstrip("/"):
            return None
        return scheme + ":" + _target_escape(quote(rest, safe=_URL_SAFE))
    if _BARE_EMAIL.match(raw):
        return mailto_target(raw)
    if raw.startswith("//"):
        raw = raw[2:]
    return "https://" + _target_escape(quote(raw, safe=_URL_SAFE))


def mailto_target(email: str) -> str | None:
    """`mailto:` link target for an address (optionally with `?subject=...`), or None if empty."""
    address, sep, query = email.strip().partition("?")
    if not address:
        return None
    target = "mailto:" + _target_escape(quote(address, safe=_MAILTO_SAFE))
    if sep:
        target += "?" + _target_escape(quote(query, safe=_MAILTO_QUERY_SAFE))
    return target


def href_display(url: str) -> str:
    """Readable, escaped text for a URL: no scheme, no `www.`, no trailing slash.

    For `mailto:` the query (`?subject=...`) is dropped: the display is just the address.
    Adapters prefer the node's own text; this is for links that have none.
    """
    text = url.strip()
    if text.lower().startswith("mailto:"):
        text = text.partition("?")[0]
    return escape_latex(_DISPLAY_PREFIX.sub("", text).rstrip("/"))
