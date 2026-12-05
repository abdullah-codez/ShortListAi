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


# ------------------------------------------------------------------ the gate (fidelity review)


def test_a_lost_hyphen_fails_the_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    """Separators are exempt only as far as the tree explains them: a dropped hyphen is a loss."""
    from shortlist.adapters.jakes import extract as jx

    page = resume_page()
    page.text(66, 270, ["-"]).text(80, 270, ["Built a full-stack tool."])
    assert extract(page).report.ok
    real = jx.runs_of

    def lossy(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        runs = real(*args, **kwargs)
        return [{**r, "text": r["text"].replace("-", "")} for r in runs]

    monkeypatch.setattr(jx, "runs_of", lossy)
    result = extract(page)
    assert not result.report.ok
    assert result.report.missing_chars == 1


def test_counting_is_per_code_point_so_a_dotted_capital_i_cannot_crash() -> None:
    from collections import Counter

    from shortlist.replica.content import _count

    counts: Counter[str] = Counter()
    _count("\u0130stanbul", counts, fold=True)  # İ lower-cases to two code points
    assert all(len(ch) == 1 for ch in counts)
    assert counts["i"] == 1
    assert counts["̇"] == 1  # the combining dot is its own code point


def test_overrides_are_validated() -> None:
    page = resume_page()
    with pytest.raises(ValueError, match="page has"):
        extract(page, overrides={99: Role.BULLET})
    with pytest.raises(ValueError, match="not a Role"):
        extract(page, overrides={5: "bullet"})


def test_an_override_on_a_header_line_is_reported_as_ignored() -> None:
    result = extract(resume_page(), overrides={1: Role.PARAGRAPH})
    assert result.report.ignored_overrides == [1]
    assert result.report.ok


def test_a_bullet_override_on_a_line_with_no_glyph_leaves_the_glyph_hint_alone() -> None:
    page = resume_page()
    page.text(LEFT, 340, ["A loose closing line under the skills"])
    loose = extract(page).report.ambiguous[-1]
    forced = extract(page, overrides={loose: Role.BULLET})
    assert forced.report.hints["glyph"] == "-"  # from the real bullets, not None


def test_a_bullet_and_an_entry_can_continue_across_a_page_break() -> None:
    first = MiniPage()
    first.text(230, 60, ["Casey Brennan"], font=BOLD, size=20)
    first.text(150, 80, ["555-0142 | casey@example.com"], size=9)
    first.text(LEFT, 116, ["EXPERIENCE"], font=BOLD, size=12).rule(LEFT, RIGHT, 120)
    first.text(LEFT, 140, ["Northwind Labs"], font=BOLD).text(473, 140, ["Jan 2020 - Present"])
    first.text(LEFT, 154, ["Backend Engineer"], font=ITALIC).text(
        509, 154, ["Austin, TX"], font=ITALIC
    )
    first.text(66, 740, ["-"]).text(
        80, 740, ["Built a billing service that cut latency by a third and"]
    )
    first.text(80, 752, ["reached every one of the twelve internal teams that used it, from"])
    second = MiniPage()
    second.text(80, 60, ["the first week it was live."])
    second.text(66, 76, ["-"]).text(80, 76, ["Wrote the deployment pipeline."])
    result = extract_content(read_pdf(build([first, second])))
    assert result.report.ok, result.report.problems
    assert result.tree is not None
    entry = result.tree.root.children[1].children[0]
    assert len(entry.children) == 2
    assert "".join(r.text for r in entry.children[0].runs).endswith("the first week it was live.")


# ------------------------------------------------------------------ user-reported fixes


def header_page() -> MiniPage:
    """A job title alone under the name, then two lines of contacts (a common layout)."""
    p = MiniPage()
    p.text(240, 60, ["Casey Brennan"], font=BOLD, size=20)
    p.text(200, 80, ["AI Engineer (Undergraduate)"], size=10)
    p.text(120, 94, ["555-0142 | casey@example.com | Salem, Massachusetts"], size=9)
    p.text(150, 106, ["github.com/casey | Portfolio"], size=9)
    p.text(LEFT, 140, ["EXPERIENCE"], font=BOLD, size=12).rule(LEFT, RIGHT, 144)
    p.text(LEFT, 164, ["Northwind Labs"], font=BOLD)
    p.text(473, 164, ["Jan 2020 - Present"])
    p.text(66, 180, ["-"]).text(80, 180, ["Built a billing service."])
    return p


def test_the_header_keeps_its_lines_a_title_alone_then_the_contacts() -> None:
    result = extract(header_page())
    assert result.report.ok, result.report.problems
    assert result.report.hints["header_lines"] == [1, 3, 2]
    tree = result.tree
    assert tree is not None
    assert tree.root.children[0].children[0].fields["text"] == "AI Engineer (Undergraduate)"


def test_an_icon_font_glyph_is_decorative_even_when_it_maps_to_text() -> None:
    import io

    import pdfplumber

    from shortlist.replica.pdfread import _page

    marks = ("#", chr(0xA7))  # a phone mark read as "#", a GitHub mark read as a section sign
    page = header_page()
    page.text(100, 94, [marks[0]], size=9).text(300, 106, [marks[1]], size=9)
    with pdfplumber.open(io.BytesIO(build([page]))) as pdf:
        raw = pdf.pages[0]
        for c in raw.chars:  # the PDF says these two glyphs are set in an icon font
            if c["text"] in marks:
                c["fontname"] = "ABCDEF+FontAwesome5Free-Solid"
        read = _page(0, raw)
    assert read.icon_glyphs == 2
    text = " ".join(ln.text for ln in read.lines)
    assert marks[0] not in text
    assert marks[1] not in text


def test_a_field_is_slotted_once_so_its_text_prints_once() -> None:
    from shortlist.replica.content import _unique_fields

    plan = _unique_fields([("title", "items"), ("items", "location"), ("title", "dates")])
    names = [f for pair in plan for f in pair if f]
    assert len(names) == len(set(names))  # no field in two slots
    assert plan[0] == ("title", "items")
    assert _unique_fields([("title", "dates"), ("org", "location")]) == [
        ("title", "dates"), ("org", "location"),
    ]  # fmt: skip


def certificates_page(*, body_gray: float | None = None) -> MiniPage:
    """A resume whose custom section lists badges: a bold name, then a gray issuer."""
    p = resume_page()
    if body_gray is not None:  # every line of the page in one gray
        p = MiniPage()
        p.text(230, 60, ["Casey Brennan"], font=BOLD, size=20, gray=body_gray)
        p.text(LEFT, 116, ["EXPERIENCE"], font=BOLD, size=12, gray=body_gray)
        p.rule(LEFT, RIGHT, 120)
        p.text(LEFT, 140, ["Northwind Labs"], font=BOLD, gray=body_gray)
        p.text(473, 140, ["Jan 2020 - Present"], gray=body_gray)
        p.text(66, 156, ["-"], gray=body_gray)
        p.text(80, 156, ["Wrote the deployment pipeline."], gray=body_gray)
    p.text(LEFT, 360, ["BADGES"], font=BOLD, size=12).rule(LEFT, RIGHT, 364)
    for k, (name, issuer) in enumerate(
        [("Cloud Practitioner", ", Example Academy"), ("Data Basics", ", Sample Institute")]
    ):
        y = 380 + 14 * k
        p.text(LEFT, y, [name], font=BOLD, gray=body_gray)
        p.text(LEFT + 6.2 * len(name), y, [issuer], gray=0.4 if body_gray is None else body_gray)
    return p


def test_same_look_lines_with_nothing_on_the_right_are_each_a_line() -> None:
    result = extract(certificates_page())
    assert result.report.ok, result.report.problems
    tree = result.tree
    assert tree is not None
    certs = tree.root.children[-1]
    assert certs.fields["type"] == "custom"
    assert [c.kind for c in certs.children] == ["paragraph", "paragraph"]
    first = certs.children[0].runs
    assert first[0].text == "Cloud Practitioner"
    assert first[0].bold
    assert first[-1].text.strip() == ", Example Academy"
    assert first[-1].color == "subtitle"  # gray text reads as the Subtitle gray


def test_gray_body_text_is_the_body_not_a_subtitle() -> None:
    result = extract(certificates_page(body_gray=0.4))
    tree = result.tree
    assert tree is not None
    runs = [r for n in tree.root.children[-1].children for r in n.runs]
    assert runs
    assert all(r.color is None for r in runs)


def test_is_gray() -> None:
    from shortlist.adapters.jakes.extract import is_gray

    assert is_gray((0.4,))
    assert is_gray((0.5, 0.5, 0.52))
    assert is_gray((0, 0, 0, 0.6))
    for color in [(0.0,), (1.0,), None]:
        assert not is_gray(color)
    assert not is_gray((0.2, 0.4, 0.8))  # a blue, not a gray
    assert not is_gray((0.1, 0.1, 0.1))  # near black is body text


def test_same_look_rows_in_a_typed_section_are_each_an_entry() -> None:
    page = certificates_page()
    page.ops = [op.replace("(BADGES)", "(CERTIFICATIONS)") for op in page.ops]
    tree = extract(page).tree
    assert tree is not None
    certs = tree.root.children[-1]
    assert certs.fields["type"] == "certifications"
    assert [c.kind for c in certs.children] == ["entry", "entry"]  # not one entry of two rows


def test_a_bold_title_over_a_bold_company_with_bullets_is_one_entry() -> None:
    p = MiniPage()
    p.text(230, 60, ["Casey Brennan"], font=BOLD, size=20)
    p.text(LEFT, 116, ["EXPERIENCE"], font=BOLD, size=12).rule(LEFT, RIGHT, 120)
    p.text(LEFT, 140, ["Backend Engineer"], font=BOLD)
    p.text(LEFT, 154, ["Northwind Labs"], font=BOLD)
    p.text(66, 170, ["-"]).text(80, 170, ["Wrote the deployment pipeline."])
    tree = extract(p).tree
    assert tree is not None
    (job,) = tree.root.children[-1].children
    assert job.kind == "entry"
    assert set(job.fields.values()) == {"Backend Engineer", "Northwind Labs"}
    assert [c.kind for c in job.children] == ["bullet"]


def _right(p: MiniPage, y: float, text: str, *, font: str = "F1", end: float = RIGHT) -> None:
    """`text` set about flush right, ending near `end` (Helvetica is close to 0.5 em a char)."""
    p.text(end - len(text) * {"F1": 5.0, "F2": 5.6, "F3": 5.0}[font], y, [text], font=font)


def projects_page() -> MiniPage:
    """Projects in the common two-row layout: title | tech, then description | a short note that
    wraps ("Internship |" then the company on the next line) or a repo path after an icon gap."""
    p = MiniPage()
    p.text(230, 60, ["Casey Brennan"], font=BOLD, size=20)
    p.text(LEFT, 116, ["PROJECTS"], font=BOLD, size=12).rule(LEFT, RIGHT, 120)
    p.text(LEFT, 140, ["Paper Planner"], font=BOLD)
    _right(p, 140, "Python, Flask, Redis, Docker", font=ITALIC)
    p.text(LEFT, 154, ["A planner that sorts daily tasks."])
    _right(p, 154, "Internship |", font=BOLD, end=RIGHT + 8)
    p.text(LEFT, 168, ["Northwind"], font=BOLD)
    p.text(66, 184, ["-"]).text(80, 184, ["Wrote the scheduler."])
    p.text(LEFT, 214, ["Tide Tracker"], font=BOLD)
    _right(p, 214, "Go, SQLite, Redis, Docker", font=ITALIC)
    # the repo path sits about 2 em after the text: a profile icon filled the gap
    desc = "A tide table for small harbours that warns owners before the water is low and the tide"
    p.text(LEFT, 228, [desc + " turns now"])
    _right(p, 228, "/tide-tracker")
    p.text(66, 244, ["-"]).text(80, 244, ["Cached the tide data."])
    return p


def test_project_rows_keep_the_tech_the_wrapped_note_and_the_repo_path() -> None:
    page = projects_page()
    lines = read_pdf(build([page])).pages[0].lines
    desc, path = lines[7].spans
    gap = (path.x0 - desc.x1) / path.size
    assert 1.5 < gap < 3.0  # narrower than a right column's gap: the icon case
    result = extract(page)
    assert result.report.ok, result.report.problems
    tree = result.tree
    assert tree is not None
    first, second = tree.root.children[-1].children  # "Northwind" did not start an entry
    assert first.items == ["Python", "Flask", "Redis", "Docker"]
    assert "Internship | Northwind" in first.fields.values()
    assert [c.kind for c in first.children] == ["bullet"]
    assert second.items == ["Go", "SQLite", "Redis", "Docker"]
    assert "/tide-tracker" in second.fields.values()
    assert all("/tide-tracker" not in v for k, v in second.fields.items() if v != "/tide-tracker")


def test_label_lines_under_a_bullet_that_did_not_wrap_are_their_own_bullets() -> None:
    p = MiniPage()
    p.text(230, 60, ["Casey Brennan"], font=BOLD, size=20)
    p.text(LEFT, 116, ["CERTIFICATIONS"], font=BOLD, size=12).rule(LEFT, RIGHT, 120)
    p.text(64, 140, ["Cloud Basics"], font=BOLD).text(130, 140, ["- Example Academy"])
    p.text(64, 154, ["Data Skills"], font=BOLD).text(124, 154, ["- Sample Institute"])
    tree = extract(p).tree
    assert tree is not None
    certs = tree.root.children[-1]
    assert len(certs.children) == 2


def _job_page(right_text: str, *, right_font: str = "F1", next_font: str = ITALIC) -> MiniPage:
    p = MiniPage()
    p.text(230, 60, ["Casey Brennan"], font=BOLD, size=20)
    p.text(LEFT, 116, ["EXPERIENCE"], font=BOLD, size=12).rule(LEFT, RIGHT, 120)
    p.text(LEFT, 140, ["Northwind Labs"], font=BOLD)
    _right(p, 140, right_text, font=right_font)
    p.text(LEFT, 154, ["Senior Engineer"], font=next_font)
    p.text(66, 170, ["-"]).text(80, 170, ["Built the scheduler for the team."])
    return p


def test_an_open_date_does_not_swallow_the_next_row() -> None:
    tree = extract(_job_page("Jan 2021 -")).tree
    assert tree is not None
    (job,) = tree.root.children[-1].children
    assert "Senior Engineer" in job.fields.values()
    assert all("Senior Engineer" not in v for k, v in job.fields.items() if k == "dates")


def test_a_tech_list_ending_in_a_plus_does_not_swallow_the_next_row() -> None:
    p = MiniPage()
    p.text(230, 60, ["Casey Brennan"], font=BOLD, size=20)
    p.text(LEFT, 116, ["PROJECTS"], font=BOLD, size=12).rule(LEFT, RIGHT, 120)
    p.text(LEFT, 140, ["Chess Engine"], font=BOLD)
    _right(p, 140, "Python, Rust, Go, C++", font=ITALIC)
    p.text(LEFT, 154, ["Course project"], font=ITALIC)
    p.text(66, 170, ["-"]).text(80, 170, ["Wrote the move search."])
    tree = extract(p).tree
    assert tree is not None
    (project,) = tree.root.children[-1].children
    assert project.items == ["Python", "Rust", "Go", "C++"]


def test_a_line_in_another_look_than_the_right_cell_is_not_its_rest() -> None:
    tree = extract(_job_page("Remote |", right_font=BOLD, next_font=ITALIC)).tree
    assert tree is not None
    (job,) = tree.root.children[-1].children
    assert "Senior Engineer" in job.fields.values()
    assert "Remote |" in job.fields.values()
