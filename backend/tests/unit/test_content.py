"""Generic content extraction (M2-T3, REPLICA_ENGINE.md §3): roles, assembly, coverage gate.

Synthetic text only. The corpus-wide ground-truth check is `test_content_synth.py`.
"""

from typing import Any

import pytest

from shortlist.docmodel.models import ContentTree
from shortlist.docmodel.pagemodel import Line, Span
from shortlist.replica.content import Role, _lead, extract_content
from shortlist.replica.pdfread import read_pdf
from tests.minipdf import MiniPage, build

BOLD, ITALIC = "F2", "F3"
LEFT, RIGHT = 54, 558


def resume_page(*, headings: bool = True) -> MiniPage:
    p = MiniPage()
    p.text(230, 60, ["Casey Brennan"], font=BOLD, size=20)
    p.text(150, 80, ["555-0142 | casey@example.com | github.com/casey"], size=9)
    if not headings:
        for i in range(12):
            p.text(LEFT, 120 + 14 * i, ["Dear reader, this is a plain line of running prose."])
        return p
    p.text(LEFT, 116, ["EXPERIENCE"], font=BOLD, size=12).rule(LEFT, RIGHT, 120)
    p.text(LEFT, 140, ["Northwind Labs"], font=BOLD)
    p.text(473, 140, ["Jan 2020 - Present"])
    p.text(LEFT, 154, ["Backend Engineer"], font=ITALIC)
    p.text(509, 154, ["Austin, TX"], font=ITALIC)
    p.text(66, 170, ["-"]).text(
        80, 170, ["Built a billing service that cut latency by a third and"]
    )
    p.text(80, 183, ["saved six hours a week for twelve internal teams."])
    p.text(66, 197, ["-"]).text(80, 197, ["Wrote the deployment pipeline."])
    p.text(LEFT, 225, ["Bluefin Analytics"], font=BOLD)
    p.text(473, 225, ["Jun 2018 - Dec 2019"])
    p.text(LEFT, 239, ["Data Analyst"], font=ITALIC)
    p.text(513, 239, ["Salem, MA"], font=ITALIC)
    p.text(66, 255, ["-"]).text(80, 255, ["Automated the weekly reporting run."])
    p.text(LEFT, 285, ["SKILLS"], font=BOLD, size=12).rule(LEFT, RIGHT, 289)
    p.text(LEFT, 306, ["Languages:"], font=BOLD).text(116, 306, ["Python, Go, SQL"])
    p.text(LEFT, 320, ["Tools:"], font=BOLD).text(90, 320, ["Docker, Redis"])
    return p


def extract(page: MiniPage, **kw: Any) -> Any:
    return extract_content(read_pdf(build([page])), **kw)


def kinds(tree: ContentTree) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []

    def walk(node: Any) -> None:
        out.append((node.kind, node.fields.get("title") or node.fields.get("name") or ""))
        for c in node.children:
            walk(c)

    walk(tree.root)
    return out


def test_a_resume_is_read_into_sections_entries_bullets_and_skills() -> None:
    result = extract(resume_page())
    assert result.report.ok, result.report.problems
    tree = result.tree
    assert tree is not None
    header, experience, skills = tree.root.children
    assert header.fields["name"] == "Casey Brennan"
    assert [c.fields["text"] for c in header.children] == [
        "555-0142", "casey@example.com", "github.com/casey",
    ]  # fmt: skip
    assert (experience.fields["type"], skills.fields["type"]) == ("experience", "skills")
    first, second = experience.children
    assert first.fields == {
        "title": "Backend Engineer", "org": "Northwind Labs", "dates": "Jan 2020 - Present",
        "location": "Austin, TX",
    }  # fmt: skip
    assert second.fields["org"] == "Bluefin Analytics"
    assert [len(first.children), len(second.children)] == [2, 1]
    wrapped = "".join(r.text for r in first.children[0].runs)
    assert wrapped.endswith("a week for twelve internal teams.")  # the wrapped line joined
    assert [(r.fields["label"], r.items) for r in skills.children] == [
        ("Languages", ["Python", "Go", "SQL"]), ("Tools", ["Docker", "Redis"]),
    ]  # fmt: skip


def test_every_entry_of_a_section_uses_one_row_geometry() -> None:
    hints = extract(resume_page()).report.hints
    rows = hints["entry_rows"]["experience"]
    assert [(r["left"]["fields"], r["right"]["fields"]) for r in rows] == [
        (["org"], ["dates"]), (["title"], ["location"]),
    ]  # fmt: skip
    assert hints["glyph"] == "-"
    assert hints["header"]["contact_separator"] == " | "


def test_the_extraction_is_deterministic() -> None:
    a, b = extract(resume_page()), extract(resume_page())
    assert a.tree == b.tree
    assert a.report == b.report


def test_a_page_with_no_headings_fails_the_gate_and_lists_unplaced_lines() -> None:
    result = extract(resume_page(headings=False))
    assert not result.report.ok
    assert len(result.report.unplaced) == 12
    assert result.report.missing_chars > 0
    assert any("no node holds" in p for p in result.report.problems)


def test_a_caller_can_settle_an_ambiguous_line() -> None:
    page = resume_page()
    page.text(LEFT, 340, ["A loose closing line under the skills"])
    base = extract(page)
    loose = base.report.ambiguous
    assert loose  # the line has no label, glyph or style to place it by
    forced = extract(page, overrides={loose[-1]: Role.SKILLS_ROW})
    assert forced.report.ok
    assert forced.report.ambiguous != loose


def test_the_report_holds_no_document_text() -> None:
    dumped = extract(resume_page()).report.model_dump_json()
    for word in ("Northwind", "Casey", "billing"):
        assert word not in dumped


# ------------------------------------------------------------------ bullet glyphs


def span(text: str, x0: float = 60.0) -> Span:
    return Span(text=text, font="F", size=10, bold=False, italic=False, color=None,
                x0=x0, x1=x0 + 5 * len(text), top=0, bottom=10)  # fmt: skip


def line(*spans: Span) -> Line:
    return Line(spans=list(spans), baseline=8, x0=spans[0].x0, x1=spans[-1].x1, top=0, bottom=10)


@pytest.mark.parametrize(
    ("first", "rest", "glyph", "text"),
    [
        (chr(0x2022), "Did a thing", chr(0x2022), "Did a thing"),
        (chr(0xF0B7), "Did a thing", chr(0xF0B7), "Did a thing"),  # Word's Symbol bullet
        ("-", "Did a thing", "-", "Did a thing"),
        (chr(0x2022) + " Did a thing", None, chr(0x2022), "Did a thing"),
        ("- Did a thing", None, "-", "Did a thing"),
        ("-not a bullet", None, None, "-not a bullet"),
        ("*Equal contribution", None, None, "*Equal contribution"),
        ("Plain text", None, None, "Plain text"),
    ],
)
def test_bullet_glyphs(first: str, rest: str | None, glyph: str | None, text: str) -> None:
    spans = [span(first)] + ([span(rest, 80)] if rest else [])
    found, body = _lead(line(*spans))
    assert found == glyph
    assert " ".join(s.text for s in body) == text
