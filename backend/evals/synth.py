"""Synthetic replica corpus generator (docs/TESTING.md → Replica manifest, M1-T9, D-48).

Renders random content trees with an adapter under randomised style specs and writes each PDF
with its exact ground truth (tree + style):

- files go to `corpus/replica/synthetic/<id>.pdf`, `<id>.tree.json` and `<id>.style.json`;
- ids are `synth-<adapter>-<seed>-<index>`, and item i depends only on (seed, i), so the same
  seed always gives the same files however many are generated;
- every file gets a manifest item with `origin: synthetic`.

All people, employers, schools and achievements are fictional, drawn from the word lists below;
nothing comes from a real resume, and nothing is scraped (D-48). Synthetic files are never
labelled as real (`origin: consented` is only for the user's files).

Usage: `python -m evals.synth --count 20 --seed 0 [--write]` (Tectonic on PATH). Without
`--write` it only reports what it would generate.
"""

import argparse
import json
import random
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

from evals.corpus import ReplicaItem
from shortlist.config import REPO_ROOT

Adapter = Literal["jakes", "generic"]
SYNTH_DIR = "replica/synthetic"  # relative to corpus/
_TIER: dict[Adapter, Literal["A", "B"]] = {"jakes": "A", "generic": "B"}
MAX_PAGES = 2  # Tier A items; longer ones are trimmed (REPLICA_ENGINE.md §2: > 2 pages is C)

# Class sizes in bp (the Jake's adapter accepts these within 0.25 bp, D-53).
BASE_SIZES = (9.963, 10.909, 11.955)
FONTS = ("latin-modern-roman", "xcharter", "carlito", "caladea", "lato", "liberation-sans",
         "liberation-serif", "source-sans-3")  # fmt: skip
# Small caps the extractor can recognise: a separate small-caps font (Latin Modern). OpenType
# small caps (XCharter, Source Sans 3) read back as capitals (D-58), so they aren't generated.
SMALLCAPS_FONTS = frozenset({"latin-modern-roman"})

FIRST = ("Avery", "Jordan", "Riley", "Casey", "Morgan", "Quinn", "Rowan", "Elliot", "Harper",
         "Sasha", "Devon", "Kai", "Noor", "Mira", "Tomas", "Lena")  # fmt: skip
LAST = ("Okafor", "Lindqvist", "Marchetti", "Haddad", "Novak", "Tanaka", "Brennan", "Duarte",
        "Achebe", "Kowalski", "Ferreira", "Nakamura", "Castillo", "Varga")  # fmt: skip
COMPANIES = ("Northwind Labs", "Bluefin Analytics", "Cedar & Pine Systems", "Harborline Health",
             "Quartzline Robotics", "Lumen Freight", "Saltmarsh Software", "Kestrel Energy",
             "Oakridge Media", "Tidewater Bank")  # fmt: skip
SCHOOLS = ("Lakeside State University", "Riverbend College", "Westmoor Institute of Technology",
           "Hollowbrook University", "Eastfield Community College")  # fmt: skip
CITIES = ("Springfield, IL", "Fairview, OR", "Madison, WI", "Georgetown, TX", "Salem, MA",
          "Franklin, TN", "Clayton, MO", "Ashland, OH")  # fmt: skip
TITLES = ("Software Engineer", "Data Analyst", "Backend Developer", "Research Assistant",
          "Product Engineer", "Site Reliability Engineer", "Machine Learning Intern",
          "Teaching Assistant", "QA Engineer")  # fmt: skip
DEGREES = (
    "Bachelor of Science in Computer Science", "Master of Science in Data Science",
    "Bachelor of Arts in Mathematics", "Associate of Science in Information Systems",
)  # fmt: skip
VERBS = ("Built", "Designed", "Migrated", "Automated", "Led", "Reduced", "Improved", "Wrote",
         "Shipped", "Refactored", "Profiled", "Documented")  # fmt: skip
OBJECTS = ("a billing service", "the deployment pipeline", "an internal search tool",
           "the reporting dashboard", "a data ingestion job", "the mobile checkout flow",
           "a caching layer", "the onboarding wizard", "integration tests")  # fmt: skip
RESULTS = ("cutting latency by 30%", "saving 6 hours a week", "for 12 internal teams",
           "with zero downtime", "reducing errors by half", "used by 4,000 customers")  # fmt: skip
TECH = ("Python", "Go", "TypeScript", "PostgreSQL", "Redis", "Docker", "Kubernetes", "React",
        "FastAPI", "Terraform", "Kafka", "Rust", "Java", "GraphQL", "AWS", "Linux")  # fmt: skip
PROJECTS = ("Tidepool", "Lanternfish", "Copperleaf", "Driftwood", "Nightjar", "Sparrowhawk")
MONTHS = ("Jan.", "Feb.", "Mar.", "Apr.", "May", "June", "July", "Aug.", "Sep.", "Oct.",
          "Nov.", "Dec.")  # fmt: skip
EN_DASH = chr(0x2013)


@dataclass(frozen=True)
class Generated:
    id: str
    tree: dict[str, Any]
    style: dict[str, Any]
    pdf: bytes
    pages: int


def item_id(adapter: Adapter, seed: int, index: int) -> str:
    return f"synth-{adapter}-{seed}-{index:04d}"


def item_rng(seed: int, index: int) -> random.Random:
    """A per-item generator: item i is the same however many items are generated."""
    return random.Random(f"{seed}:{index}")  # noqa: S311 - test data, not security


def manifest_item(adapter: Adapter, seed: int, index: int, *, pages: int) -> ReplicaItem:
    ident = item_id(adapter, seed, index)
    return ReplicaItem(
        id=ident,
        path=f"{SYNTH_DIR}/{ident}.pdf",
        origin="synthetic",
        source_kind="latex",
        expected_tier=_TIER[adapter],
        expected_adapter=adapter,
        pages=pages,
    )


# ------------------------------------------------------------------ trees


def _dates(rng: random.Random, *, present: bool = True) -> str:
    start = rng.randint(2012, 2022)
    if present and rng.random() < 0.3:
        end = "Present"
    else:
        end = f"{rng.choice(MONTHS)} {start + rng.randint(1, 3)}"
    return f"{rng.choice(MONTHS)} {start} {EN_DASH} {end}"


def _bullet(rng: random.Random, node_id: str) -> dict[str, Any]:
    verb, obj, result = rng.choice(VERBS), rng.choice(OBJECTS), rng.choice(RESULTS)
    tech = rng.choice(TECH)
    roll = rng.random()
    if roll < 0.3:  # a bold keyword, as many resumes have
        runs = [{"text": f"{verb} {obj} in "}, {"text": tech, "bold": True},
                {"text": f", {result}"}]  # fmt: skip
    elif roll < 0.4:  # a link inside the bullet
        runs = [{"text": f"{verb} {obj} ("}, {"text": "write-up", "url": "https://example.com/notes"},
                {"text": f"), {result}"}]  # fmt: skip
    else:
        runs = [{"text": f"{verb} {obj} using {tech}, {result}"}]
    return {"id": node_id, "kind": "bullet", "runs": runs}


def tree(rng: random.Random) -> dict[str, Any]:
    """A random content tree of a fictional person (DOCUMENT_MODEL.md ids, D-49)."""
    first, last = rng.choice(FIRST), rng.choice(LAST)
    handle = f"{first}{last}".lower()
    contacts: list[dict[str, str]] = [
        {"type": "phone", "text": f"555-01{rng.randint(10, 99)}-{rng.randint(1000, 9999)}"},
        {"type": "email", "text": f"{handle}@example.com"},
        # no `url`: the renderer links these itself (a url equal to that would be redundant)
        {"type": "link", "text": f"linkedin.com/in/{handle}"},
        {"type": "link", "text": f"github.com/{handle}"},
    ]  # fmt: skip
    if rng.random() < 0.3:
        contacts.insert(1, {"type": "location", "text": rng.choice(CITIES)})
    header = {
        "id": "header", "kind": "header", "fields": {"name": f"{first} {last}"},
        "children": [{"id": f"c{k}", "kind": "contact", "fields": c}
                     for k, c in enumerate(contacts, start=1)],
    }  # fmt: skip
    sections: list[dict[str, Any]] = []

    def section(stype: str, title: str) -> dict[str, Any]:
        fields = {"type": stype, "title": title}
        node: dict[str, Any] = {
            "id": f"s{len(sections) + 1}", "kind": "section", "fields": fields, "children": [],
        }  # fmt: skip
        sections.append(node)
        return node

    if rng.random() < 0.3:
        s = section("summary", "Summary")
        text = (f"{rng.choice(TITLES)} with {rng.randint(2, 9)} years of experience in "
                f"{rng.choice(TECH)} and {rng.choice(TECH)}.")  # fmt: skip
        s["children"] = [{"id": f"{s['id']}.p1", "kind": "paragraph", "runs": [{"text": text}]}]
    s = section("education", "Education")
    for k in range(1, rng.randint(1, 2) + 1):
        fields = {"org": rng.choice(SCHOOLS), "location": rng.choice(CITIES),
                  "title": rng.choice(DEGREES), "dates": _dates(rng, present=False)}  # fmt: skip
        s["children"].append({"id": f"{s['id']}.e{k}", "kind": "entry", "fields": fields})
    s = section("experience", "Experience")
    for k in range(1, rng.randint(1, 3) + 1):
        e: dict[str, Any] = {
            "id": f"{s['id']}.e{k}", "kind": "entry",
            "fields": {"title": rng.choice(TITLES), "dates": _dates(rng),
                       "org": rng.choice(COMPANIES), "location": rng.choice(CITIES)},
        }  # fmt: skip
        e["children"] = [_bullet(rng, f"{e['id']}.b{b}") for b in range(1, rng.randint(2, 4) + 1)]
        s["children"].append(e)
    if rng.random() < 0.7:
        s = section("projects", "Projects")
        for k in range(1, rng.randint(1, 2) + 1):
            fields = {"title": rng.choice(PROJECTS), "dates": _dates(rng)}
            if rng.random() < 0.4:  # a linked project title
                fields["url"] = "https://example.com/project"
            e = {"id": f"{s['id']}.e{k}", "kind": "entry", "fields": fields,
                 "items": rng.sample(TECH, 3)}  # fmt: skip
            count = rng.randint(1, 3)
            e["children"] = [_bullet(rng, f"{e['id']}.b{b}") for b in range(1, count + 1)]
            s["children"].append(e)
    if rng.random() < 0.3:
        s = section("leadership", "Leadership")
        fields = {
            "title": "Chapter President",
            "dates": _dates(rng, present=False),
            "org": f"{rng.choice(SCHOOLS)} Coding Club",
            "location": rng.choice(CITIES),
        }
        s["children"].append({"id": f"{s['id']}.e1", "kind": "entry", "fields": fields,
                              "children": [_bullet(rng, f"{s['id']}.e1.b1")]})  # fmt: skip
    s = section("skills", "Technical Skills")
    for k, label in enumerate(["Languages", "Frameworks", "Tools", "Cloud"][: rng.randint(2, 4)]):
        row = {"id": f"{s['id']}.r{k + 1}", "kind": "skills_row", "fields": {"label": label}}
        s["children"].append({**row, "items": rng.sample(TECH, 4)})
    if rng.random() < 0.2:
        s = section("custom", "Interests")
        picks = rng.sample(["Chess", "Trail running", "Baking", "Go"], 2)
        s["children"] = [{"id": f"{s['id']}.p{k}", "kind": "paragraph", "runs": [{"text": t}]}
                         for k, t in enumerate(picks, start=1)]  # fmt: skip
    return {"root": {"id": "doc", "kind": "document", "children": [header, *sections]}}


# ------------------------------------------------------------------ styles


def style(rng: random.Random) -> dict[str, Any]:
    """A random style the Jake's adapter can render and the extractor can read back."""
    font = rng.choice(FONTS)
    smallcaps = font in SMALLCAPS_FONTS and rng.random() < 0.6
    margin = rng.choice((36, 40, 45, 50, 54))
    side = rng.choice((36, 40, 45, 50))
    ref = {"family": font, "match": "chosen"}
    link_style = rng.choice(("underline", "underline", "plain", "colored"))
    colors = ({"text": "#000000", "heading": "#1f3a5f", "rule": "#1f3a5f", "link": "#1f5fa8"}
              if link_style == "colored" else {})  # fmt: skip
    return {
        "adapter": "jakes",
        "page": {"size": rng.choice(("letter", "a4")),
                 "margins_pt": {"top": margin, "bottom": margin, "left": side, "right": side}},
        "fonts": {"body": ref, "heading": ref, "name": ref,
                  "base_size_pt": rng.choice(BASE_SIZES),
                  "name_size_pt": rng.choice((20.0, 22.0, 24.787)),
                  "heading_size_pt": rng.choice((11.955, 12.0, 13.0))},
        "colors": colors,
        "header": {"align": rng.choice(("center", "center", "left")),
                   "name_bold": rng.random() < 0.8, "name_smallcaps": False,
                   "contact_separator": rng.choice((" | ", " | ", " / ")),
                   "contact_lines": rng.choice((1, 1, 2))},
        "heading": {"case": "smallcaps" if smallcaps else rng.choice(("as_is", "upper")),
                    "bold": (not smallcaps) and rng.random() < 0.5,
                    "rule": rng.choice(("below", "below", "above")), "rule_weight_pt": 0.4},
        "entry_rows": [{"left": {"fields": ["title"]}, "right": {"fields": ["dates"]}},
                       {"left": {"fields": ["org"]}, "right": {"fields": ["location"]}}],
        "bullets": {"glyph": rng.choice((chr(0x2022), chr(0x2022), chr(0x25AA)))},
        "skills": {"label_bold": rng.random() < 0.8,
                   "label_suffix": rng.choice((":", ":", " -")),
                   "separator": rng.choice((", ", ", ", " | "))},
        "links": {"style": link_style},
    }  # fmt: skip


# ------------------------------------------------------------------ rendering


def _trim(tree_data: dict[str, Any]) -> bool:
    """Drop one bullet from the longest entry; False when there is nothing left to drop."""
    best: dict[str, Any] | None = None
    for s in tree_data["root"]["children"][1:]:
        for e in s.get("children", []):
            bullets = e.get("children", [])
            if len(bullets) > 1 and (best is None or len(bullets) > len(best["children"])):
                best = e
    if best is None:
        return False
    best["children"].pop()
    return True


def generate_item(adapter: Adapter, seed: int, index: int, *, tectonic: str) -> Generated:
    """One synthetic item, compiled, at most MAX_PAGES pages."""
    if adapter != "jakes":
        raise ValueError(f"no synthetic generator for {adapter!r} yet (the generic adapter is M2)")
    from shortlist.adapters.jakes.render import JakesAdapter
    from shortlist.compile.pages import page_count
    from shortlist.compile.tectonic import compile_tex
    from shortlist.docmodel.models import ContentTree, StyleSpec

    rng = item_rng(seed, index)
    tree_data, style_data = tree(rng), style(rng)
    adapter_ = JakesAdapter()
    spec = StyleSpec.model_validate(style_data)
    while True:
        t = ContentTree.model_validate(tree_data)
        tex = adapter_.render(t, spec).tex
        pdf = compile_tex(tex, tectonic=tectonic, timeout_s=300, assets=adapter_.assets(spec)).pdf
        pages = page_count(pdf)
        if pages <= MAX_PAGES or not _trim(tree_data):
            return Generated(
                item_id(adapter, seed, index), t.model_dump(mode="json", exclude_none=True),
                spec.model_dump(mode="json", exclude_none=True), pdf, pages,
            )  # fmt: skip


def write(items: list[Generated], corpus: Path, adapter: Adapter, seed: int) -> None:
    """Write the files and add their manifest items (replacing earlier synthetic items with the
    same ids; other items are kept as they are)."""
    out = corpus / SYNTH_DIR
    out.mkdir(parents=True, exist_ok=True)
    for g in items:
        (out / f"{g.id}.pdf").write_bytes(g.pdf)
        for kind, data in (("tree", g.tree), ("style", g.style)):
            text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
            (out / f"{g.id}.{kind}.json").write_text(text, encoding="utf-8", newline="\n")
    manifest = corpus / "replica" / "manifest.yaml"
    data = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
    ids = {g.id for g in items}
    kept = [i for i in data.get("items") or [] if i.get("id") not in ids]
    new = [
        manifest_item(adapter, seed, int(g.id.rsplit("-", 1)[1]), pages=g.pages).model_dump(
            mode="json", exclude_none=True
        )
        for g in items
    ]
    head = (
        "# Replica eval manifest (schema: docs/TESTING.md → Replica manifest, D-46).\n"
        "# Validate with: cd backend && uv run python -m evals.corpus\n"
    )
    body = yaml.safe_dump({"items": kept + new}, sort_keys=False, allow_unicode=True)
    manifest.write_text(head + body, encoding="utf-8", newline="\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic replica corpus items.")
    parser.add_argument("--adapter", choices=sorted(_TIER), default="jakes")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--write", action="store_true", help="write files and the manifest")
    parser.add_argument("--corpus", type=Path, default=REPO_ROOT / "corpus")
    args = parser.parse_args(argv)
    if not args.write:
        first = item_id(args.adapter, args.seed, 0)
        print(f"eval-synth: would generate {args.count} items from {first}; pass --write.")
        return 0
    tectonic = shutil.which("tectonic")
    if tectonic is None:
        print("eval-synth: tectonic not found on PATH")
        return 1
    items = [
        generate_item(args.adapter, args.seed, i, tectonic=tectonic) for i in range(args.count)
    ]
    write(items, args.corpus, args.adapter, args.seed)
    print(f"eval-synth: wrote {len(items)} items to {args.corpus / SYNTH_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
