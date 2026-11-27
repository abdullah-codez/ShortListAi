# ruff: noqa: E501  (verbatim sample sentences)
"""The canonical Jake's sample (the fictional "Jake Ryan" from jakegut/resume, MIT) as a content
tree and style spec. M1-T3 renders it and compares it with the original template's output."""

from typing import Any

from shortlist.docmodel.models import ContentTree, StyleSpec

EN_DASH = chr(0x2013)
RSQUO = chr(0x2019)
LM = {"family": "latin-modern-roman", "match": "exact"}


def _bullets(prefix: str, texts: list[str | list[dict[str, Any]]]) -> list[dict[str, Any]]:
    out = []
    for i, text in enumerate(texts, start=1):
        runs = [{"text": text}] if isinstance(text, str) else text
        out.append({"id": f"{prefix}.b{i}", "kind": "bullet", "runs": runs})
    return out


def _entry(
    eid: str, bullets: list[str | list[dict[str, Any]]] | None = None, **fields: Any
) -> dict[str, Any]:
    items = fields.pop("items", [])
    node: dict[str, Any] = {
        "id": eid,
        "kind": "entry",
        "fields": fields,
        "children": _bullets(eid, bullets or []),
    }
    if items:
        node["items"] = items
    return node


def tree_data() -> dict[str, Any]:
    d = EN_DASH
    return {
        "root": {
            "id": "doc",
            "kind": "document",
            "children": [
                {
                    "id": "header",
                    "kind": "header",
                    "fields": {"name": "Jake Ryan"},
                    "children": [
                        {"id": "c1", "kind": "contact", "fields": {"type": "phone", "text": "123-456-7890"}},
                        {"id": "c2", "kind": "contact",
                         "fields": {"type": "email", "text": "jake@su.edu", "url": "mailto:x@x.com"}},
                        {"id": "c3", "kind": "contact",
                         "fields": {"type": "link", "text": "linkedin.com/in/jake", "url": "https://linkedin.com/in/..."}},
                        {"id": "c4", "kind": "contact",
                         "fields": {"type": "link", "text": "github.com/jake", "url": "https://github.com/..."}},
                    ],
                },
                {
                    "id": "s1", "kind": "section", "fields": {"title": "Education", "type": "education"},
                    "children": [
                        _entry("s1.e1", org="Southwestern University", location="Georgetown, TX",
                               title="Bachelor of Arts in Computer Science, Minor in Business",
                               dates=f"Aug. 2018 {d} May 2021"),
                        _entry("s1.e2", org="Blinn College", location="Bryan, TX",
                               title="Associate" + RSQUO + "s in Liberal Arts",
                               dates=f"Aug. 2014 {d} May 2018"),
                    ],
                },
                {
                    "id": "s2", "kind": "section", "fields": {"title": "Experience", "type": "experience"},
                    "children": [
                        _entry("s2.e1", [
                            "Developed a REST API using FastAPI and PostgreSQL to store data from learning management systems",
                            "Developed a full-stack web application using Flask, React, PostgreSQL and Docker to analyze GitHub data",
                            "Explored ways to visualize GitHub collaboration in a classroom setting",
                        ], title="Undergraduate Research Assistant", dates=f"June 2020 {d} Present",
                           org="Texas A&M University", location="College Station, TX"),
                        _entry("s2.e2", [
                            "Communicate with managers to set up campus computers used on campus",
                            "Assess and troubleshoot computer problems brought by students, faculty and staff",
                            "Maintain upkeep of computers, classroom equipment, and 200 printers across campus",
                        ], title="Information Technology Support Specialist", dates=f"Sep. 2018 {d} Present",
                           org="Southwestern University", location="Georgetown, TX"),
                        _entry("s2.e3", [
                            [{"text": "Explored methods to generate video game dungeons based off of "},
                             {"text": "The Legend of Zelda", "italic": True}],
                            "Developed a game in Java to test the generated dungeons",
                            "Contributed 50K+ lines of code to an established codebase via Git",
                            "Conducted a human subject study to determine which video game dungeon generation technique is enjoyable",
                            "Wrote an 8-page paper and gave multiple presentations on-campus",
                            "Presented virtually to the World Conference on Computational Intelligence",
                        ], title="Artificial Intelligence Research Assistant", dates=f"May 2019 {d} July 2019",
                           org="Southwestern University", location="Georgetown, TX"),
                    ],
                },
                {
                    "id": "s3", "kind": "section", "fields": {"title": "Projects", "type": "projects"},
                    "children": [
                        _entry("s3.e1", [
                            "Developed a full-stack web application using with Flask serving a REST API with React as the frontend",
                            "Implemented GitHub OAuth to get data from user" + RSQUO + "s repositories",
                            "Visualized GitHub data to show collaboration",
                            "Used Celery and Redis for asynchronous tasks",
                        ], title="Gitlytics", items=["Python", "Flask", "React", "PostgreSQL", "Docker"],
                           dates=f"June 2020 {d} Present"),
                        _entry("s3.e2", [
                            "Developed a Minecraft server plugin to entertain kids during free time for a previous job",
                            "Published plugin to websites gaining 2K+ downloads and an average 4.5/5-star review",
                            "Implemented continuous delivery using TravisCI to build the plugin upon new a release",
                            "Collaborated with Minecraft server administrators to suggest features and get feedback about the plugin",
                        ], title="Simple Paintball", items=["Spigot API", "Java", "Maven", "TravisCI", "Git"],
                           dates=f"May 2018 {d} May 2020"),
                    ],
                },
                {
                    "id": "s4", "kind": "section", "fields": {"title": "Technical Skills", "type": "skills"},
                    "children": [
                        {"id": "s4.r1", "kind": "skills_row", "fields": {"label": "Languages"},
                         "items": ["Java", "Python", "C/C++", "SQL (Postgres)", "JavaScript", "HTML/CSS", "R"]},
                        {"id": "s4.r2", "kind": "skills_row", "fields": {"label": "Frameworks"},
                         "items": ["React", "Node.js", "Flask", "JUnit", "WordPress", "Material-UI", "FastAPI"]},
                        {"id": "s4.r3", "kind": "skills_row", "fields": {"label": "Developer Tools"},
                         "items": ["Git", "Docker", "TravisCI", "Google Cloud Platform", "VS Code",
                                   "Visual Studio", "PyCharm", "IntelliJ", "Eclipse"]},
                        {"id": "s4.r4", "kind": "skills_row", "fields": {"label": "Libraries"},
                         "items": ["pandas", "NumPy", "Matplotlib"]},
                    ],
                },
            ],
        }
    }  # fmt: skip


def style_data() -> dict[str, Any]:
    return {
        "adapter": "jakes",
        "page": {"size": "letter", "margins_pt": {"top": 36, "bottom": 36, "left": 36, "right": 36}},
        "fonts": {"body": dict(LM), "heading": dict(LM), "name": dict(LM),
                  "base_size_pt": 11, "name_size_pt": 24.787, "heading_size_pt": 11.955},
        "header": {"align": "center", "name_bold": True, "name_smallcaps": False,
                   "contact_separator": " | ", "contact_lines": 1},
        "heading": {"case": "smallcaps", "bold": False, "rule": "below", "rule_weight_pt": 0.4},
        "entry_rows": [{"left": {"fields": ["title"]}, "right": {"fields": ["dates"]}},
                       {"left": {"fields": ["org"]}, "right": {"fields": ["location"]}}],
        "bullets": {"glyph": chr(0x2022)},
        "skills": {"label_bold": True, "label_suffix": ":", "separator": ", "},
        "links": {"style": "underline"},
    }  # fmt: skip


def tree() -> ContentTree:
    return ContentTree.model_validate(tree_data())


def style() -> StyleSpec:
    return StyleSpec.model_validate(style_data())
