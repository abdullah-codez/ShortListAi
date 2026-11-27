"""PDF pages as grayscale images (pypdfium2), for previews and visual comparisons.

v1 bug S10: pypdfium2 documents and pages were never closed, and on Windows the open handle
could block the next compile from replacing the PDF. Every object here is closed explicitly,
on every path (`try/finally`), and the returned arrays own their memory.
"""

import struct
import zlib

import numpy as np
import numpy.typing as npt
import pypdfium2 as pdfium

DEFAULT_DPI = 100
PNG_SIGNATURE = bytes([0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A])


def render_pages(
    pdf: bytes, dpi: float = DEFAULT_DPI, *, color: bool = False
) -> list[npt.NDArray[np.uint8]]:
    """Every page as a uint8 array: 2-D grayscale (0 = black), or H x W x 3 RGB with `color`."""
    doc = pdfium.PdfDocument(pdf)
    try:
        images = []
        for i in range(len(doc)):
            page = doc[i]
            try:
                bitmap = page.render(scale=dpi / 72, grayscale=not color, rev_byteorder=color)
                try:
                    array = np.array(bitmap.to_numpy(), dtype=np.uint8, copy=True)
                finally:
                    bitmap.close()
            finally:
                page.close()
            array = array.reshape(array.shape[0], array.shape[1], -1)
            images.append(array[:, :, :3] if color else array[:, :, 0])
        return images
    finally:
        doc.close()


def page_count(pdf: bytes) -> int:
    """The number of pages, without rendering any (checked before rendering, D-54)."""
    doc = pdfium.PdfDocument(pdf)
    try:
        return len(doc)
    finally:
        doc.close()


def page_sizes(pdf: bytes) -> list[tuple[float, float]]:
    """Every page's (width, height) in PDF points."""
    doc = pdfium.PdfDocument(pdf)
    try:
        sizes = []
        for i in range(len(doc)):
            page = doc[i]
            try:
                sizes.append((page.get_width(), page.get_height()))
            finally:
                page.close()
        return sizes
    finally:
        doc.close()


Glyph = tuple[float, float, float, float]  # x0, top, x1, bottom in PDF points, origin top-left


def glyph_boxes(pdf: bytes) -> list[list[tuple[Glyph, Glyph]]]:
    """Every page's glyphs as (ink box, font box) pairs. The font box runs from the font's ascent
    to its descent (the PDF's text bbox); the ink box is what is actually drawn."""
    doc = pdfium.PdfDocument(pdf)
    try:
        out = []
        for i in range(len(doc)):
            page = doc[i]
            try:
                height = page.get_height()
                text = page.get_textpage()
                try:
                    pairs = []
                    for c in range(text.count_chars()):
                        if text.get_text_range(c, 1).isspace():
                            continue
                        left, bottom, right, top = text.get_charbox(c)
                        fleft, fbottom, fright, ftop = text.get_charbox(c, loose=True)
                        if right > left and top > bottom and fright > fleft and ftop > fbottom:
                            pairs.append((
                                (left, height - top, right, height - bottom),
                                (fleft, height - ftop, fright, height - fbottom),
                            ))  # fmt: skip
                    out.append(pairs)
                finally:
                    text.close()
            finally:
                page.close()
        return out
    finally:
        doc.close()


def page_text(pdf: bytes) -> list[str]:
    """Every page's extracted text (for identity checks)."""
    doc = pdfium.PdfDocument(pdf)
    try:
        out = []
        for i in range(len(doc)):
            page = doc[i]
            try:
                text = page.get_textpage()
                try:
                    out.append(text.get_text_range())
                finally:
                    text.close()
            finally:
                page.close()
        return out
    finally:
        doc.close()


def png_bytes(image: npt.NDArray[np.uint8]) -> bytes:
    """Encode a grayscale (H x W) or RGB (H x W x 3) uint8 image as PNG, stdlib only."""
    if image.ndim == 2:
        color_type, channels = 0, 1
    elif image.ndim == 3 and image.shape[2] == 3:
        color_type, channels = 2, 3
    else:
        raise ValueError(f"unsupported image shape {image.shape}")
    height, width = image.shape[0], image.shape[1]
    rows = np.ascontiguousarray(image, dtype=np.uint8).reshape(height, width * channels)
    raw = np.hstack([np.zeros((height, 1), dtype=np.uint8), rows]).tobytes()  # filter 0 per row

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + crc

    header = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    body = chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
    return PNG_SIGNATURE + body
