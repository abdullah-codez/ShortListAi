"""PDF pages as grayscale images (pypdfium2), for previews and visual comparisons.

v1 bug S10: pypdfium2 documents and pages were never closed, and on Windows the open handle
could block the next compile from replacing the PDF. Every object here is closed explicitly,
on every path (`try/finally`), and the returned arrays own their memory.
"""

import numpy as np
import numpy.typing as npt
import pypdfium2 as pdfium

DEFAULT_DPI = 100


def render_pages(pdf: bytes, dpi: float = DEFAULT_DPI) -> list[npt.NDArray[np.uint8]]:
    """Every page as a 2-D uint8 array (0 = black, 255 = white)."""
    doc = pdfium.PdfDocument(pdf)
    try:
        images = []
        for i in range(len(doc)):
            page = doc[i]
            try:
                bitmap = page.render(scale=dpi / 72, grayscale=True)
                try:
                    array = np.array(bitmap.to_numpy(), dtype=np.uint8, copy=True)
                finally:
                    bitmap.close()
            finally:
                page.close()
            images.append(array.reshape(array.shape[0], array.shape[1], -1)[:, :, 0])
        return images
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
