"""Tiny stdlib-only PDF probes for tests: link targets and page count.

Tectonic writes compressed object streams, so the raw bytes are inflated before searching.
This is good enough for our own test PDFs; real PDF reading is pdfplumber (M1-T6).
"""

import re
import zlib

_STREAM = re.compile(rb"stream\r?\n")
_URI = re.compile(rb"/URI\s*\(((?:\\.|[^\\)])*)\)")
_PAGE = re.compile(rb"/Type\s*/Page(?![s\w])")
_PDF_STRING_ESCAPE = re.compile(rb"\\([()\\])")


def _inflated(pdf: bytes) -> bytes:
    parts = [pdf]
    for m in _STREAM.finditer(pdf):
        try:
            parts.append(zlib.decompressobj().decompress(pdf[m.end() :]))
        except zlib.error:
            continue
    return b"\n".join(parts)


def link_targets(pdf: bytes) -> list[str]:
    blob = _inflated(pdf)
    return [
        _PDF_STRING_ESCAPE.sub(rb"\1", m.group(1)).decode("latin-1") for m in _URI.finditer(blob)
    ]


def page_count(pdf: bytes) -> int:
    return len(_PAGE.findall(_inflated(pdf)))


_BASEFONT = re.compile(rb"/BaseFont\s*/([A-Za-z0-9+\-_.]+)")


def font_names(pdf: bytes) -> set[str]:
    """Embedded font names, without the `ABCDEF+` subset prefix."""
    names = {m.group(1).decode("latin-1") for m in _BASEFONT.finditer(_inflated(pdf))}
    # CFF-based OpenType fonts also appear as a Type0 wrapper named "<font>-Identity-H".
    return {n.split("+", 1)[-1].removesuffix("-Identity-H") for n in names}
