"""A small synthetic document for docmodel tests. Fictional person; never real resume text."""

from itertools import count
from typing import Any
from uuid import UUID

from shortlist.docmodel.models import DocumentVersion

DOC_ID = UUID("00000000-0000-4000-8000-000000000001")
RESUME_ID = UUID("00000000-0000-4000-8000-000000000002")


def bullet(node_id: str, text: str, **extra: Any) -> dict[str, Any]:
    return {"id": node_id, "kind": "bullet", "runs": [{"text": text}], **extra}


def tree_data() -> dict[str, Any]:
    return {
        "root": {
            "id": "doc",
            "kind": "document",
            "children": [
                {
                    "id": "header",
                    "kind": "header",
                    "fields": {"name": "Alex Example"},
                    "children": [
                        {
                            "id": "c1",
                            "kind": "contact",
                            "fields": {"type": "email", "text": "alex@example.com"},
                        },
                        {
                            "id": "c2",
                            "kind": "contact",
                            "fields": {"type": "text", "text": "Data Analyst"},
                        },
                    ],
                },
                {
                    "id": "s1",
                    "kind": "section",
                    "fields": {"title": "Summary", "type": "summary"},
                    "children": [
                        {
                            "id": "s1.p1",
                            "kind": "paragraph",
                            "runs": [{"text": "Backend engineer."}],
                        }
                    ],
                },
                {
                    "id": "s2",
                    "kind": "section",
                    "fields": {"title": "Experience", "type": "experience"},
                    "children": [
                        {
                            "id": "s2.e1",
                            "kind": "entry",
                            "fields": {
                                "title": "Engineer",
                                "org": "Examplecorp",
                                "dates": "2022 - Present",
                            },
                            "items": ["Python"],
                            "children": [
                                bullet("s2.e1.b1", "Built REST APIs"),
                                bullet("s2.e1.b2", "Wrote tests", pinned=True),
                                bullet("s2.e1.b3", "Old bullet", hidden=True),
                            ],
                        },
                        {
                            "id": "s2.e2",
                            "kind": "entry",
                            "fields": {"title": "Intern", "org": "Samplesoft"},
                            "children": [bullet("s2.e2.b1", "Fixed bugs")],
                        },
                    ],
                },
                {
                    "id": "s3",
                    "kind": "section",
                    "fields": {"title": "Projects", "type": "projects"},
                    "children": [
                        {
                            "id": "s3.e1",
                            "kind": "entry",
                            "fields": {"title": "Toy compiler"},
                            "children": [bullet("s3.e1.b1", "Parsed things")],
                        },
                    ],
                },
                {
                    "id": "s4",
                    "kind": "section",
                    "fields": {"title": "Skills", "type": "skills"},
                    "children": [
                        {
                            "id": "s4.r1",
                            "kind": "skills_row",
                            "fields": {"label": "Languages"},
                            "items": ["Python", "SQL"],
                        }
                    ],
                },
                {
                    "id": "s5",
                    "kind": "section",
                    "fields": {"title": "More experience", "type": "experience"},
                    "children": [],
                },
            ],
        }
    }


def style_data() -> dict[str, Any]:
    font = {"family": "latin-modern-roman", "match": "exact"}
    return {
        "adapter": "jakes",
        "page": {
            "size": "letter",
            "margins_pt": {"top": 36, "bottom": 36, "left": 36, "right": 36},
        },
        "fonts": {
            "body": font,
            "heading": font,
            "name": font,
            "base_size_pt": 11,
            "name_size_pt": 24,
            "heading_size_pt": 12,
        },
        "entry_rows": [{"left": {"fields": ["org"]}, "right": {"fields": ["dates"]}}],
    }


def version(**overrides: Any) -> DocumentVersion:
    data: dict[str, Any] = {
        "document_id": str(DOC_ID),
        "resume_id": str(RESUME_ID),
        "kind": "tailored",
        "version": 0,
        "parent_version": None,
        "tree": tree_data(),
        "style": style_data(),
        "created_by": "ingest",
    }
    data.update(overrides)
    return DocumentVersion.model_validate(data)


def id_factory(prefix: str = "n_test") -> Any:
    counter = count(1)
    return lambda: f"{prefix}{next(counter)}"


# Fact id -> the node it quotes (None for context facts).
FACTS: dict[str, str | None] = {
    "F1": "s2.e1.b1",  # backs the visible bullet "Built REST APIs"
    "F2": None,  # context fact
    "F3": None,
    "F4": "s2.e1.b3",  # backs a hidden bullet only
    "F9": "s9.e9.b9",  # quotes a node that no longer exists
    "F5": "s2.e2.b1",  # quotes a bullet in the Samplesoft entry
}
