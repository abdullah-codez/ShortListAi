"""A minimal PDF writer for tests: standard-14 fonts, exact glyph positions, rules, links and an
image, so PageModel cases can control every gap. Synthetic text only."""

from dataclasses import dataclass, field

FONTS = {"F1": "Helvetica", "F2": "Helvetica-Bold", "F3": "Helvetica-Oblique"}


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


@dataclass
class MiniPage:
    ops: list[str] = field(default_factory=list)
    links: list[tuple[str, tuple[float, float, float, float]]] = field(default_factory=list)
    image: tuple[float, float, float, float] | None = None
    height: float = 792
    origin_y: float = 0  # the MediaBox's lower-left y (most PDFs use 0)
    rotate: int = 0  # the page's /Rotate

    def _y(self, y_top: float) -> float:
        return self.origin_y + self.height - y_top

    def text(
        self, x: float, y_top: float, parts: list[str | float], *, font: str = "F1",
        size: float = 10, tracking: float = 0, vertical: bool = False,
        gray: float | None = None,
    ) -> "MiniPage":  # fmt: skip
        """Text at (x, baseline y from the top). Numbers are TJ adjustments in 1/1000 em:
        negative widens the gap (-150 adds 0.15 em). `tracking` is letter-spacing in points
        (Tc); `vertical` sets the text rotated 90 degrees; `gray` fills it gray (0 black,
        1 white)."""
        items = " ".join(f"({_esc(p)})" if isinstance(p, str) else f"{p:g}" for p in parts)
        m = "0 1 -1 0" if vertical else "1 0 0 1"
        op = (
            f"BT /{font} {size:g} Tf {tracking:g} Tc {m} {x:g} {self._y(y_top):g} Tm"
            f" [{items}] TJ ET"
        )
        self.ops.append(op if gray is None else f"q {gray:g} g {op} Q")
        return self

    def rule(self, x0: float, x1: float, y_top: float, weight: float = 0.4) -> "MiniPage":
        y = self._y(y_top)
        self.ops.append(f"{weight:g} w {x0:g} {y:g} m {x1:g} {y:g} l S")
        return self

    def link(self, uri: str, x0: float, top: float, x1: float, bottom: float) -> "MiniPage":
        self.links.append((uri, (x0, self._y(bottom), x1, self._y(top))))
        return self


def build(pages: list[MiniPage], *, producer: str = "minipdf") -> bytes:
    objs: list[bytes] = []

    def add(body: str | bytes) -> int:
        objs.append(body.encode("latin-1") if isinstance(body, str) else body)
        return len(objs)

    font_ids = {
        k: add(f"<< /Type /Font /Subtype /Type1 /BaseFont /{v} >>") for k, v in FONTS.items()
    }
    image_id = add(b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray"
                   b" /BitsPerComponent 8 /Length 1 >>\nstream\n\x80\nendstream")  # fmt: skip
    fonts = " ".join(f"/{k} {i} 0 R" for k, i in font_ids.items())
    page_ids = []
    for page in pages:
        ops = list(page.ops)
        if page.image:
            x0, top, x1, bottom = page.image
            ops.append(
                f"q {x1 - x0:g} 0 0 {bottom - top:g} {x0:g} {page._y(bottom):g} cm /Im1 Do Q"
            )
        stream = "\n".join(ops).encode("latin-1")
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        annots = [
            add(f"<< /Type /Annot /Subtype /Link /Rect [{' '.join(f'{v:g}' for v in rect)}]"
                f" /Border [0 0 0] /A << /S /URI /URI ({_esc(uri)}) >> >>")
            for uri, rect in page.links
        ]  # fmt: skip
        annot_list = " ".join(f"{a} 0 R" for a in annots)
        page_ids.append(add(
            f"<< /Type /Page /Parent PARENT /Rotate {page.rotate}"
            f" /MediaBox [0 {page.origin_y:g} 612 {page.origin_y + page.height:g}]"
            f" /Resources << /Font << {fonts} >> /XObject << /Im1 {image_id} 0 R >> >>"
            f" /Contents {content} 0 R /Annots [{annot_list}] >>"
        ))  # fmt: skip
    info = add(f"<< /Producer ({_esc(producer)}) /Creator (tests) >>")
    kids = " ".join(f"{i} 0 R" for i in page_ids)
    real_pages_id = add(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>")
    catalog = add(f"<< /Type /Catalog /Pages {real_pages_id} 0 R >>")
    # the Pages object comes last, so page dicts name it by a placeholder until its id is known
    objs = [o.replace(b"/Parent PARENT", b"/Parent %d 0 R" % real_pages_id) for o in objs]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += (f"trailer\n<< /Size {len(objs) + 1} /Root {catalog} 0 R /Info {info} 0 R >>\n"
            f"startxref\n{xref}\n%%EOF\n").encode()  # fmt: skip
    return bytes(out)
