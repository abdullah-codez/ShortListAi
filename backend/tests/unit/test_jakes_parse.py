"""Jake's code-pane parser (M1-T8, DOCUMENT_MODEL.md → Parsing contract, D-59).

Done-when: stability holds for 100% of synthetic docs, and raw/rejection tests pass.
"""

import copy
import uuid
from typing import Any

import pytest
from pydantic import TypeAdapter

from shortlist.adapters.jakes.parse import TexParseError, parse_runs
from shortlist.adapters.jakes.render import JakesAdapter
from shortlist.docmodel.apply import apply_studio_ops
from shortlist.docmodel.models import ContentTree, DocumentVersion, Node, StudioOp, StyleSpec
from tests import jakes_sample
from tests.integration.test_layout_map import document

ADAPTER = JakesAdapter()
EN = chr(0x2013)


def version(
    data: dict[str, Any] | None = None, style: dict[str, Any] | None = None
) -> DocumentVersion:
    return DocumentVersion(
        document_id=uuid.uuid4(), resume_id=uuid.uuid4(), kind="base", version=0,
        parent_version=None, tree=ContentTree.model_validate(data or jakes_sample.tree_data()),
        style=StyleSpec.model_validate(style or jakes_sample.style_data()), created_by="ingest",
    )  # fmt: skip


def tex_of(v: DocumentVersion) -> str:
    return ADAPTER.render(v.tree, v.style).tex


def node(tree: ContentTree, node_id: str) -> Node:
    stack = [tree.root]
    while stack:
        n = stack.pop()
        if n.id == node_id:
            return n
        stack.extend(n.children)
    raise KeyError(node_id)


# ------------------------------------------------------------------ stability


@pytest.mark.parametrize("n", range(20))
def test_render_parse_render_is_stable(n: int) -> None:
    """Every layout-gate document (raw nodes, empty bullets, two pages, all fonts) round trips,
    including through the slow path (a trailing newline makes the text differ)."""
    v = version(*document(n))
    tex = tex_of(v)
    for text in (tex, tex + "\n"):
        result = ADAPTER.parse(text, v)
        assert result.tree == v.tree
        assert result.style == v.style
        assert result.raw_nodes == []
        assert tex_of(version(result.tree.model_dump(mode="json"),
                              result.style.model_dump(mode="json"))) == tex  # fmt: skip


def test_hidden_nodes_survive_an_edit_nearby() -> None:
    data = jakes_sample.tree_data()
    bullets = data["root"]["children"][2]["children"][0]["children"]
    bullets[1]["hidden"] = True
    v = version(data)
    edited = tex_of(v).replace("Developed a REST API", "Designed a REST API")
    tree = ADAPTER.parse(edited, v).tree
    entry = node(tree, "s2.e1")
    assert [c.id for c in entry.children] == ["s2.e1.b1", "s2.e1.b2", "s2.e1.b3"]
    assert entry.children[1].hidden


# ------------------------------------------------------------------ edits


def test_a_bullet_edit_keeps_bold_italic_and_links() -> None:
    v = version()
    edited = tex_of(v).replace(
        "Developed a REST API using FastAPI",
        r"Built a \textbf{REST API} with \textit{FastAPI} (\href{https://x.com/a}{\underline{docs}})",
    )
    bullet = node(ADAPTER.parse(edited, v).tree, "s2.e1.b1")
    assert bullet.origin == "user"
    styled = [(r.text, r.bold, r.italic, r.url) for r in bullet.runs]
    assert ("REST API", True, False, None) in styled
    assert ("FastAPI", False, True, None) in styled
    assert ("docs", False, False, "https://x.com/a") in styled


def test_skills_section_title_name_dates_and_contacts_read_back() -> None:
    v = version()
    tex = tex_of(v)
    tex = tex.replace(r"{: pandas, NumPy, Matplotlib}", r"{: pandas, NumPy, SciPy}")
    tex = tex.replace(r"\section{Experience}", r"\section{Work \& Research}")
    tex = tex.replace("Jake Ryan", "Jacob Ryan")
    tex = tex.replace(f"June 2020 {EN} Present", f"June 2020 {EN} May 2022", 1)
    tex = tex.replace("123-456-7890", "555-010-0199")
    result = ADAPTER.parse(tex, v)
    t = result.tree
    assert node(t, "s4.r4").items == ["pandas", "NumPy", "SciPy"]
    assert node(t, "s2").fields["title"] == "Work & Research"
    assert node(t, "header").fields["name"] == "Jacob Ryan"
    assert node(t, "s2.e1").fields["dates"] == f"June 2020 {EN} May 2022"
    assert node(t, "s2.e1").fields["location"] == "College Station, TX"  # a comma in a value
    assert node(t, "c1").fields["text"] == "555-010-0199"
    assert result.raw_nodes == []


def test_deleting_and_reordering_lines_deletes_and_reorders_nodes() -> None:
    v = version()
    lines = tex_of(v).split("\n")
    b1 = next(i for i, line in enumerate(lines) if "%@n:s2.e1.b1" in line)
    b2 = next(i for i, line in enumerate(lines) if "%@n:s2.e1.b2" in line)
    lines[b1], lines[b2] = lines[b2], lines[b1]
    lines = [line for line in lines if "%@n:s2.e1.b3" not in line]
    entry = node(ADAPTER.parse("\n".join(lines), v).tree, "s2.e1")
    assert [c.id for c in entry.children] == ["s2.e1.b2", "s2.e1.b1"]


# ------------------------------------------------------------------ raw fallback


def test_a_line_that_leaves_the_grammar_becomes_raw_with_its_id() -> None:
    v = version()
    edited = tex_of(v).replace(r"\resumeItem{Explored ways", r"\resumeItem{\hfill Explored ways")
    result = ADAPTER.parse(edited, v)
    raw = node(result.tree, "s2.e1.b3")
    assert raw.kind == "raw"
    assert raw.latex is not None
    assert raw.latex.startswith(r"\resumeItem{\hfill Explored")
    assert result.raw_nodes == ["s2.e1.b3"]


def test_new_unmarked_lines_become_a_raw_node_there() -> None:
    v = version()
    edited = tex_of(v).replace(
        "  \\resumeSubHeadingListEnd", "  \\resumeSubHeadingListEnd\n\\vspace{2pt}", 1
    )
    result = ADAPTER.parse(edited, v)
    section = node(result.tree, "s1")
    assert section.children[-1].kind == "raw"
    assert section.children[-1].latex == r"\vspace{2pt}"
    assert result.raw_nodes == [section.children[-1].id]


def test_raw_nodes_drop_comments_and_crlf_is_normalised() -> None:
    v = version()
    edited = (
        tex_of(v)
        .replace(
            "  \\resumeSubHeadingListEnd", "  \\resumeSubHeadingListEnd\n\\vspace{2pt} % spacing", 1
        )
        .replace("\n", "\r\n")
    )
    section = node(ADAPTER.parse(edited, v).tree, "s1")
    assert section.children[-1].latex == r"\vspace{2pt}"


def test_an_edited_raw_node_stays_raw() -> None:
    data = jakes_sample.tree_data()
    data["root"]["children"][1]["children"].append(
        {"id": "x1", "kind": "raw", "latex": r"\vspace{7pt}"}
    )
    v = version(data)
    edited = tex_of(v).replace(r"\vspace{7pt}", r"\vspace{3pt}")
    raw = node(ADAPTER.parse(edited, v).tree, "x1")
    assert (raw.kind, raw.latex, raw.origin) == ("raw", r"\vspace{3pt}", "user")


# ------------------------------------------------------------------ preamble


def test_preamble_additions_become_raw_preamble() -> None:
    v = version()
    edited = tex_of(v).replace(
        "\\begin{document}", "\\setlength{\\parskip}{0pt}\n\\begin{document}", 1
    )
    result = ADAPTER.parse(edited, v)
    assert result.style.raw_preamble == r"\setlength{\parskip}{0pt}"
    again = version(result.tree.model_dump(mode="json"), result.style.model_dump(mode="json"))
    assert (
        ADAPTER.parse(tex_of(again) + "\n", again).style.raw_preamble
        == r"\setlength{\parskip}{0pt}"
    )


def test_editing_a_generated_preamble_line_is_refused() -> None:
    v = version()
    edited = tex_of(v).replace("\\usepackage{latexsym}", "\\usepackage{xcolor}", 1)
    with pytest.raises(TexParseError, match="style panel") as exc:
        ADAPTER.parse(edited, v)
    assert exc.value.line > 1


# ------------------------------------------------------------------ rejection


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ((r"\resumeItem{Explored ways", r"\resumeItem{{Explored ways"), "unmatched {"),
        ((r"\resumeItemListEnd", r"\resumeItemListEnd}"), "unmatched }"),
        (("\\begin{document}", "\\begin{document}\n\\begin{center}"), "never closed|doesn't match"),
        (("%@end:s2.e1", "%@end:s2.e2"), "without its %@begin"),
        (("\\begin{document}", "\\input{x}\n\\begin{document}"), "isn't allowed"),
        (
            (r"\resumeItem{Explored ways", r"\input{secret} \resumeItem{Explored ways"),
            "isn't allowed",
        ),
    ],
)
def test_broken_edits_are_rejected_with_a_line(change: tuple[str, str], message: str) -> None:
    v = version()
    tex = tex_of(v)
    edited = tex.replace(change[0], change[1], 1)
    assert edited != tex
    with pytest.raises(TexParseError, match=message) as exc:
        ADAPTER.parse(edited, v)
    assert exc.value.line >= 1
    assert exc.value.col >= 1


def test_missing_document_environment_is_rejected() -> None:
    with pytest.raises(TexParseError):
        ADAPTER.parse("hello", version())


# ------------------------------------------------------------------ grammar pieces and wiring


def test_inline_runs_unescape_what_the_renderer_escapes() -> None:
    runs = parse_runs(r"50\% of \$1M \& R\&D \textbf{\_core} \textasciitilde{}x")
    assert "".join(r["text"] for r in runs) == "50% of $1M & R&D _core ~x"
    assert [r for r in runs if r.get("bold")] == [{"text": "_core", "bold": True}]


def test_replace_tex_studio_op_uses_the_parser() -> None:
    v = version()
    edited = tex_of(v).replace("Jake Ryan", "Jacob Ryan")
    op = TypeAdapter(StudioOp).validate_python({"op": "replace_tex", "tex": edited})
    out = apply_studio_ops(v, [op], parse_tex=ADAPTER.parse_tex)
    assert node(out.tree, "header").fields["name"] == "Jacob Ryan"


def test_replace_tex_accepts_only_changes_to_edited_nodes() -> None:
    """DOCUMENT_MODEL.md → Change tracking (M1-T10 review): a re-save leaves changes pending."""
    from shortlist.docmodel.models import Change

    v = version()
    pending = [
        Change(op_id=f"op{n}", op="rewrite_bullet", node_id=f"s2.e1.b{n}", before=None,
               after=None, reason="r")
        for n in (1, 2)
    ]  # fmt: skip
    v = v.model_copy(update={"changes": pending})
    same = TypeAdapter(StudioOp).validate_python({"op": "replace_tex", "tex": tex_of(v)})
    out = apply_studio_ops(v, [same], parse_tex=ADAPTER.parse_tex)
    assert [c.status for c in out.changes] == ["pending", "pending"]
    edited = tex_of(v).replace("Developed a REST API using FastAPI", "Built a REST API")
    op = TypeAdapter(StudioOp).validate_python({"op": "replace_tex", "tex": edited})
    out = apply_studio_ops(v, [op], parse_tex=ADAPTER.parse_tex)
    assert [c.status for c in out.changes] == ["accepted", "pending"]


def _pending(v: DocumentVersion, *changes: Any) -> DocumentVersion:
    return v.model_copy(update={"changes": list(changes)})


def _save(v: DocumentVersion, tex: str) -> DocumentVersion:
    op = TypeAdapter(StudioOp).validate_python({"op": "replace_tex", "tex": tex})
    return apply_studio_ops(v, [op], parse_tex=ADAPTER.parse_tex)


def _rewrite(node_id: str, n: int, text: str) -> Any:
    from shortlist.docmodel.models import Change

    return Change(op_id=f"op{n}", op="rewrite_bullet", node_id=node_id,
                  before={"runs": [{"text": text}]}, after=None, reason="r")  # fmt: skip


def _drop_line(tex: str, marker: str) -> str:
    return "\n".join(ln for ln in tex.split("\n") if marker not in ln)


def test_deleting_a_sibling_leaves_the_others_pending() -> None:
    """Truth audit: an insert or delete among siblings moves nobody."""
    v = _pending(version(), _rewrite("s2.e1.b1", 1, "Old one"), _rewrite("s2.e1.b2", 2, "Old two"))
    out = _save(v, _drop_line(tex_of(v), "%@n:s2.e1.b3"))
    assert [c.status for c in out.changes] == ["pending", "pending"]
    # ... and a surviving change still rejects back to its `before`.
    reject = TypeAdapter(StudioOp).validate_python({"op": "reject_change", "op_id": "op2"})
    back = apply_studio_ops(out, [reject], parse_tex=ADAPTER.parse_tex)
    assert [r.text for r in node(back.tree, "s2.e1.b2").runs] == ["Old two"]


def test_adding_a_raw_line_leaves_the_siblings_pending() -> None:
    v = _pending(version(), _rewrite("s2.e1.b1", 1, "Old one"), _rewrite("s2.e1.b2", 2, "Old two"))
    lines = tex_of(v).split("\n")
    at = next(i for i, ln in enumerate(lines) if "%@n:s2.e1.b1" in ln)
    out = _save(v, "\n".join([*lines[: at + 1], r"\vspace{2pt}", *lines[at + 1 :]]))
    assert [c.status for c in out.changes] == ["pending", "pending"]


def test_a_real_reorder_accepts_only_the_moved_node() -> None:
    v = _pending(version(), _rewrite("s2.e1.b1", 1, "Old one"), _rewrite("s2.e1.b3", 3, "Old 3"))
    lines = tex_of(v).split("\n")
    b1 = next(i for i, ln in enumerate(lines) if "%@n:s2.e1.b1" in ln)
    b3 = next(i for i, ln in enumerate(lines) if "%@n:s2.e1.b3" in ln)
    moved = [*lines[:b1], *lines[b1 + 1 : b3 + 1], lines[b1], *lines[b3 + 1 :]]  # b1 to the end
    out = _save(v, "\n".join(moved))
    assert [c.status for c in out.changes] == ["accepted", "pending"]


def test_editing_a_bullet_leaves_its_entrys_change_pending() -> None:
    """Truth audit: an edited child doesn't make its entry the user's, or accept its change."""
    from shortlist.docmodel.models import Change

    tech = Change(op_id="t", op="rewrite_tech", node_id="s3.e1",
                  before={"items": ["Python"]}, after=None, reason="r")  # fmt: skip
    v = _pending(version(), tech)
    edited = tex_of(v).replace("Visualized GitHub data", "Charted GitHub data")
    out = _save(v, edited)
    assert out.changes[0].status == "pending"
    assert node(out.tree, "s3.e1").origin == node(v.tree, "s3.e1").origin
    assert [
        b.origin
        for b in node(out.tree, "s3.e1").children
        if "Charted" in "".join(r.text for r in b.runs)
    ] == ["user"]


def test_a_move_whose_anchor_sibling_is_deleted_is_settled() -> None:
    from shortlist.docmodel.models import Change

    before = {"parent_id": "s2.e1", "after_id": "s2.e1.b3"}
    move = Change(op_id="m", op="move", node_id="s2.e1.b1", before=before, after=None, reason="r")
    v = _pending(version(), move)
    out = _save(v, _drop_line(tex_of(v), "%@n:s2.e1.b3"))
    assert out.changes[0].status == "accepted"


def test_swapping_two_siblings_accepts_exactly_one_of_them() -> None:
    """Truth audit note: a swap is one move; which side counts is the LCS tie-break, pinned here."""
    from shortlist.docmodel.apply import _moved

    assert len(_moved(["a", "b", "c"], ["b", "a", "c"])) == 1
    assert _moved(["a", "b", "c"], ["a", "c"]) == set()  # a delete moves nobody
    assert _moved(["a", "b", "c"], ["b", "c", "a"]) == {"a"}


def test_parse_never_mutates_the_base() -> None:
    v = version()
    before = copy.deepcopy(v.model_dump(mode="json"))
    ADAPTER.parse(tex_of(v).replace("Jake Ryan", "Jacob Ryan"), v)
    assert v.model_dump(mode="json") == before


# ------------------------------------------------------------------ review fixes (M1-T7/T8 review)


def test_any_skills_row_can_be_edited() -> None:
    """H4: rows before the last end in a line break."""
    v = version()
    edited = tex_of(v).replace(r"\textbf{Languages}{: Java, ", r"\textbf{Languages}{: Kotlin, ", 1)
    row = node(ADAPTER.parse(edited, v).tree, "s4.r1")
    assert (row.kind, row.items[0]) == ("skills_row", "Kotlin")


def test_a_broken_skills_row_is_rejected_not_made_raw() -> None:
    """B3: raw LaTeX inside the skills list would break the compile."""
    v = version()
    edited = tex_of(v).replace(
        r"\textbf{Libraries}{: pandas", r"\textbf{Libraries}\hfill{: pandas", 1
    )
    with pytest.raises(TexParseError, match="no longer matches"):
        ADAPTER.parse(edited, v)


def test_hidden_items_block_rewriting_their_parent_as_latex() -> None:
    """H5: a raw entry would lose its hidden bullets for good."""
    data = jakes_sample.tree_data()
    data["root"]["children"][2]["children"][0]["children"][1]["hidden"] = True
    v = version(data)
    edited = tex_of(v).replace(
        r"\resumeSubheading{Undergraduate", r"\resumeSubheading{\hfill Undergraduate", 1
    )
    with pytest.raises(TexParseError, match="unhide"):
        ADAPTER.parse(edited, v)


def test_a_project_without_tech_can_change_its_dates() -> None:
    """H6: the empty tech list isn't a missing field."""
    data = jakes_sample.tree_data()
    project = data["root"]["children"][3]["children"][0]
    project.pop("items")
    v = version(data)
    edited = tex_of(v).replace(f"June 2020 {EN} Present", f"June 2020 {EN} June 2021")
    entry = node(ADAPTER.parse(edited, v).tree, "s3.e1")
    assert entry.kind == "entry"
    assert entry.fields["dates"] == f"June 2020 {EN} June 2021"
    assert entry.items == []


def test_a_link_target_the_template_refuses_makes_the_bullet_raw() -> None:
    v = version()
    edited = tex_of(v).replace(
        "Developed a REST API", r"Developed \href{javascript:alert(1)}{\underline{x}} a REST API", 1
    )
    assert node(ADAPTER.parse(edited, v).tree, "s2.e1.b1").kind == "raw"


def test_changing_the_name_lines_styling_is_refused() -> None:
    v = version()
    edited = tex_of(v).replace(r"\fontsize{24.787bp}", r"\fontsize{30bp}", 1)
    with pytest.raises(TexParseError, match="style panel"):
        ADAPTER.parse(edited, v)
