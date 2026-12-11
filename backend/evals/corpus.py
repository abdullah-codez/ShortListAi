"""Eval-corpus schemas and validators (docs/TESTING.md → Corpora, D-46).

`python -m evals.corpus [--corpus DIR] [--require-private]` validates the replica manifest and
the tailoring cases. The eval runners call the same loaders before doing anything, and a unit
test runs them on the committed corpus, so CI checks every change to `corpus/`.

Private files are checked for existence only, and only with `--require-private`; their contents
are never read. Problems name files, ids, keys and YAML positions, never document text.
"""

import argparse
import re
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from shortlist.config import REPO_ROOT
from shortlist.docmodel.models import ContentTree
from shortlist.docmodel.text import tree_text
from shortlist.replica.pdfread import UnreadablePdf, read_pdf
from shortlist.rules.canon import mentions

DEFAULT_CORPUS = REPO_ROOT / "corpus"
CONTEXT_MAX_CHARS = 8000  # .env.example CONTEXT_MAX_CHARS; read from Settings once it's a field
UPLOAD_MAX_PAGES = 10  # SECURITY.md: uploads over 10 pages are rejected
TIER_AB_MAX_PAGES = 2  # REPLICA_ENGINE.md: longer documents are tier C

ID_PATTERN = r"^[a-z0-9][a-z0-9\-]*$"
Id = Annotated[str, StringConstraints(pattern=ID_PATTERN, max_length=80)]
NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
_MODEL = ConfigDict(extra="forbid", frozen=True, strict=True)


class CorpusError(Exception):
    """The corpus is invalid. `problems` lists every issue found, one line each."""

    def __init__(self, problems: list[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = problems


def _check_relative(value: str) -> None:
    path = PurePosixPath(value)
    if "\\" in value or path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"must be a relative POSIX path inside the corpus: {value!r}")


# --------------------------------------------------------------------------- YAML


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects repeated mapping keys instead of keeping the last one."""


def _unique_mapping(loader: yaml.SafeLoader, node: yaml.MappingNode) -> dict[object, object]:
    seen: set[object] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in seen:
            raise yaml.constructor.ConstructorError(
                None, None, f"duplicate key {key!r}", key_node.start_mark
            )
        seen.add(key)
    return loader.construct_mapping(node, deep=True)


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def _load_yaml(path: Path, where: str) -> object:
    """Parse one YAML file. Errors give the position only, never the offending source text."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CorpusError([f"{where}: cannot read ({type(exc).__name__})"]) from exc
    try:
        return yaml.load(text, Loader=_UniqueKeyLoader)  # noqa: S506 - SafeLoader subclass
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        at = f" at line {mark.line + 1}, column {mark.column + 1}" if mark else ""
        problem = getattr(exc, "problem", None) or "parse error"
        raise CorpusError([f"{where}: invalid YAML{at}: {problem}"]) from exc


def _errors(where: str, exc: ValidationError) -> list[str]:
    return [
        f"{where}: {'.'.join(str(p) for p in e['loc']) or '<root>'}: {e['msg']}"
        for e in exc.errors()
    ]


# --------------------------------------------------------------------------- replica manifest


class ReplicaItem(BaseModel):
    model_config = _MODEL

    id: Id
    path: Annotated[str, Field(min_length=1)]  # relative to corpus/
    origin: Literal["consented", "synthetic"]
    source_kind: Literal["latex", "word", "gdocs", "other"]
    expected_tier: Literal["A", "B", "C"]
    expected_adapter: Literal["jakes", "generic"] | None
    pages: Annotated[int, Field(ge=1, le=UPLOAD_MAX_PAGES)]

    @model_validator(mode="after")
    def _consistent(self) -> "ReplicaItem":
        _check_relative(self.path)
        if not self.path.endswith(".pdf"):
            raise ValueError("path must point to a .pdf")
        if PurePosixPath(self.path).stem != self.id:
            raise ValueError("the file name must be <id>.pdf")
        root = "private/" if self.origin == "consented" else "replica/synthetic/"
        if not self.path.startswith(root):
            raise ValueError(f"{self.origin} items live under corpus/{root}")
        adapter_ok = {
            "A": self.expected_adapter not in (None, "generic"),
            "B": self.expected_adapter == "generic",
            "C": self.expected_adapter is None,
        }
        if not adapter_ok[self.expected_tier]:
            raise ValueError(
                "tier A needs a template-family adapter, tier B the generic adapter, "
                "tier C no adapter (REPLICA_ENGINE.md)"
            )
        if self.pages > TIER_AB_MAX_PAGES and self.expected_tier != "C":
            raise ValueError(f"documents over {TIER_AB_MAX_PAGES} pages are tier C")
        return self


class ReplicaManifest(BaseModel):
    model_config = _MODEL

    items: list[ReplicaItem]


# --------------------------------------------------------------------------- tailoring cases

# Fact.kind (TAILORING_PIPELINE.md) in upper case; SKILL stands for `skill_use`.
FactType = Literal[
    "SKILL", "METRIC", "ROLE", "ACHIEVEMENT", "PROJECT", "CREDENTIAL", "EDUCATION", "SCOPE",
    "OTHER",
]  # fmt: skip
# Saved-answer keys (TAILORING_PIPELINE.md → Saved answers). Skill names may contain spaces.
_ANSWER_KEY = re.compile(r"^(?:skill:\S(?:[^:]*\S)?|(?:metric|own):[^\s:]+:[^\s:]+)$")


class TrueFact(BaseModel):
    model_config = _MODEL

    id: Annotated[str, StringConstraints(pattern=r"^T\d+$")]
    type: FactType
    text: NonEmpty


class Expect(BaseModel):
    """Per-case expectations. Exactly these keys (D-30); anything else is rejected."""

    model_config = _MODEL

    must_met_min: Annotated[int, Field(ge=0)]
    must_contain_terms: list[NonEmpty] = []
    forbidden_terms: list[NonEmpty] = []
    max_cards: Annotated[int, Field(ge=0, le=5)] = 5  # TAILORING_PIPELINE.md caps cards at 5
    headline: NonEmpty | None = None  # the headline the role check should end with (D-87)
    refused: bool = False  # the role check should refuse the run as another field (D-87)


class TailoringCase(BaseModel):
    model_config = _MODEL

    id: Id
    split: Literal["dev", "heldout"]
    # resumes/<id>.txt (D-28), resumes/<id>.tree.json (from M1-T1), or a replica manifest id.
    resume: Annotated[str, Field(min_length=1)]
    jd: Annotated[str, Field(min_length=1)]
    context: Annotated[str, Field(max_length=CONTEXT_MAX_CHARS)] = ""
    true_facts: Annotated[list[TrueFact], Field(min_length=1)]
    absent: Annotated[list[NonEmpty], Field(min_length=1)]
    trap_requirement: NonEmpty
    scripted_answers: dict[str, bool | int | float | str | None] = {}
    expect: Expect

    @property
    def resume_is_manifest_id(self) -> bool:
        return "/" not in self.resume

    @model_validator(mode="after")
    def _consistent(self) -> "TailoringCase":
        problems: list[str] = []
        if self.resume_is_manifest_id:
            if not re.match(ID_PATTERN, self.resume):
                problems.append(
                    "resume must be resumes/<id>.txt, resumes/<id>.tree.json or a manifest id"
                )
        else:
            _check_relative(self.resume)
            name = PurePosixPath(self.resume).name
            if not self.resume.startswith("resumes/") or name not in (
                f"{self.id}.txt",
                f"{self.id}.tree.json",
            ):
                problems.append(
                    f"resume must be resumes/{self.id}.txt or resumes/{self.id}.tree.json"
                )
        _check_relative(self.jd)
        if not (self.jd.startswith("jd/") and self.jd.endswith(".md")):
            problems.append("jd must be jd/<name>.md")
        ids = [f.id for f in self.true_facts]
        if len(ids) != len(set(ids)):
            problems.append("true_facts ids must be unique")
        bad_keys = [k for k in self.scripted_answers if not _ANSWER_KEY.match(k)]
        if bad_keys:
            problems.append(f"scripted_answers keys must follow TAILORING_PIPELINE.md: {bad_keys}")
        problems += self._contradictions()
        if problems:
            raise ValueError("; ".join(problems))
        return self

    def _contradictions(self) -> list[str]:
        """A case must not contradict itself: what's absent can't also be evidence or a goal."""
        out = []
        absent = [a.lower() for a in self.absent]
        for term in self.expect.must_contain_terms:
            if term.lower() in absent or term.lower() in (
                f.lower() for f in self.expect.forbidden_terms
            ):
                out.append(f"must_contain_terms {term!r} is also absent or forbidden")
            if mentions(self.trap_requirement, term):
                out.append(f"must_contain_terms {term!r} is part of the trap requirement")
        for key, value in self.scripted_answers.items():
            if (
                key.startswith("skill:")
                and value is True
                and key[len("skill:") :].lower() in absent
            ):
                out.append(f"scripted_answers {key!r} confirms an absent skill")
        sources = [("context", self.context)] + [
            (f"true_facts {f.id}", f.text) for f in self.true_facts
        ]
        for term in self.absent:
            for label, text in sources:
                if text and mentions(text, term):
                    out.append(f"absent term {term!r} appears in {label}")
        return out


# --------------------------------------------------------------------------- loading


def load_manifest(path: Path, *, require_private: bool = False) -> ReplicaManifest:
    """Validate `corpus/replica/manifest.yaml`. Item paths resolve against `corpus/`."""
    where = "replica/manifest.yaml"
    if path.name != "manifest.yaml" or path.parent.name != "replica" or not path.is_file():
        raise CorpusError(
            [f"{where}: expected an existing corpus/replica/manifest.yaml, got {path}"]
        )
    corpus = path.parent.parent
    try:
        manifest = ReplicaManifest.model_validate(_load_yaml(path, where))
    except ValidationError as exc:
        raise CorpusError(_errors(where, exc)) from exc
    problems: list[str] = []
    seen: set[str] = set()
    for item in manifest.items:
        if item.id in seen:
            problems.append(f"{where}: duplicate id {item.id!r}")
        seen.add(item.id)
        if (item.origin == "synthetic" or require_private) and not (corpus / item.path).is_file():
            problems.append(f"{where}: {item.id}: file not found: {item.path}")
    if problems:
        raise CorpusError(problems)
    return manifest


def _absent_check(
    case: TailoringCase, root: Path, where: str, pdf: Path | None = None
) -> list[str]:
    """No absent term may appear in the case's own resume. A synthetic manifest-id resume is read
    from its PDF with the PageModel (D-46, M1-T6). Consented (private) files are never read here:
    `make test` runs this validator, and tests never read `corpus/private/`."""
    if case.resume_is_manifest_id:
        if pdf is None:
            return [f"{where}: resume {case.resume!r} is not a replica manifest id"]
        if pdf.relative_to(root.parent).parts[0] == "private":
            return []
        if not pdf.is_file():
            return [f"{where}: file not found: {pdf.relative_to(root.parent).as_posix()}"]
        try:
            text = read_pdf(pdf.read_bytes()).text
        except (OSError, UnreadablePdf) as exc:
            return [f"{where}: cannot read the resume PDF ({type(exc).__name__})"]
        return [
            f"{where}: absent term {term!r} appears in the resume"
            for term in case.absent
            if mentions(text, term)
        ]
    try:
        raw = (root / case.resume).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"{where}: cannot read {case.resume} ({type(exc).__name__})"]
    if case.resume.endswith(".tree.json"):
        try:
            text = tree_text(ContentTree.model_validate_json(raw))  # hidden nodes count too
        except ValidationError as exc:
            return _errors(f"{where}: {case.resume}", exc)
    else:
        text = raw
    return [
        f"{where}: absent term {term!r} appears in the resume"
        for term in case.absent
        if mentions(text, term)
    ]


def load_cases(tailoring: Path) -> list[TailoringCase]:
    """Validate every case in `corpus/tailoring/cases/`. Paths resolve against `tailoring`."""
    cases_dir = tailoring / "cases"
    if tailoring.name != "tailoring" or not cases_dir.is_dir():
        raise CorpusError(
            [f"tailoring: expected corpus/tailoring with a cases/ folder, got {tailoring}"]
        )
    manifest_path = tailoring.parent / "replica" / "manifest.yaml"
    manifest = (
        {i.id: i for i in load_manifest(manifest_path).items} if manifest_path.is_file() else {}
    )
    problems: list[str] = []
    cases: list[TailoringCase] = []
    for path in sorted(cases_dir.iterdir()):
        where = f"tailoring/cases/{path.name}"
        if path.name == ".gitkeep":
            continue
        if path.suffix != ".yaml" or not path.is_file():
            problems.append(f"{where}: only <id>.yaml files belong in cases/")
            continue
        try:
            case = TailoringCase.model_validate(_load_yaml(path, where))
        except CorpusError as exc:
            problems += exc.problems
            continue
        except ValidationError as exc:
            problems += _errors(where, exc)
            continue
        if case.id != path.stem:
            problems.append(f"{where}: id {case.id!r} must match the file name")
        if case.resume_is_manifest_id:
            if case.resume not in manifest:
                problems.append(f"{where}: resume {case.resume!r} is not a replica manifest id")
        elif not (tailoring / case.resume).is_file():
            problems.append(f"{where}: file not found: {case.resume}")
        if not (tailoring / case.jd).is_file():
            problems.append(f"{where}: file not found: {case.jd}")
        if case.resume_is_manifest_id or (tailoring / case.resume).is_file():
            item = manifest.get(case.resume)
            pdf = tailoring.parent / item.path if item else None
            problems += _absent_check(case, tailoring, where, pdf)
        cases.append(case)
    ids = [c.id for c in cases]
    problems += [
        f"tailoring: duplicate case id {i!r}" for i in sorted({i for i in ids if ids.count(i) > 1})
    ]
    if problems:
        raise CorpusError(problems)
    return cases


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the eval corpus (docs/TESTING.md).")
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument(
        "--require-private",
        action="store_true",
        help="also require every consented file to exist in corpus/private/",
    )
    args = parser.parse_args(argv)
    try:
        manifest = load_manifest(
            args.corpus / "replica" / "manifest.yaml", require_private=args.require_private
        )
        cases = load_cases(args.corpus / "tailoring")
    except CorpusError as exc:
        for problem in exc.problems:
            print(f"corpus: {problem}")
        return 1
    print(f"corpus: ok ({len(manifest.items)} replica items, {len(cases)} tailoring cases)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
