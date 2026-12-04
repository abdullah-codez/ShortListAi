"""Replica eval runner (`make eval-replica`; REVISED.md §8, Gate M2).

Runs ingest (`worker.assess`) over the synthetic corpus in the manifest and over the real resumes in
`corpus/private/real_resume_dataset/` (when present), then prints the Gate M2 table and writes an
HTML side-by-side report (original vs replica pages) to `backend/evals/reports/replica.html`.

Gate M2 (REVISED.md §8):
- no resume crashes ingest;
- silent text loss is 0 (a `ready` replica holds every letter and digit of the original);
- the replica's page count matches the original's on at least 80%;
- ingest p50 is at most 30 s;
- a person looks at the report for 10 resumes and calls at least 7 acceptable (not computed here).

The console shows metrics and item ids only: real resumes appear as `real-NN`, never by name or
text.
The HTML report is a local file under the gitignored `backend/evals/reports/` and shows page images
(use `--no-images` to leave them out). Line tolerance and SSIM are not computed: they are not gates.

`--validate-only` only validates the manifest (what CI runs: it has no real corpus and no time for a
full eval).
"""

import argparse
import shutil
import statistics
import sys
import time
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from evals.corpus import CorpusError, load_manifest
from shortlist import rendering
from shortlist.adapters.base import UnsupportedStyle
from shortlist.compile.pages import page_count, png_bytes, render_pages
from shortlist.compile.support import SUPPORT_ASSETS
from shortlist.compile.tectonic import CompileFailed, compile_tex
from shortlist.config import REPO_ROOT, Settings, compile_env
from shortlist.docmodel.models import DocumentVersion
from shortlist.docmodel.text import tree_text
from shortlist.replica.pdfread import read_pdf
from shortlist.replica.report import PagePair, ReportItem, render_report
from shortlist.worker import Outcome, assess

PRIVATE_DIR = REPO_ROOT / "corpus" / "private" / "real_resume_dataset"
REPORT_PATH = Path(__file__).parent / "reports" / "replica.html"
SHOW_DEFAULT = 10  # REVISED.md §8: the report covers 10 resumes
PAGE_MATCH_MIN = 0.80  # REVISED.md §8
INGEST_P50_MAX_S = 30.0  # REVISED.md §8
REPORT_DPI = 80  # report pictures
COMPILE_TIMEOUT_S = 120.0


@dataclass
class Result:
    id: str
    origin: str  # synthetic | real
    status: str = "crashed"
    tier: str | None = None
    original_pages: int = 0
    replica_pages: int | None = None
    seconds: float = 0.0
    missing_lines: int = 0
    silent_loss: int = 0  # letters and digits of a `ready` original that its tree lacks
    extra_text: int = 0  # letters and digits the replica PDF shows that the original doesn't
    crash: str | None = None  # the exception type, never its message
    notes: list[str] = field(default_factory=list)
    pages: list[PagePair] | None = None
    missing_text: list[str] = field(default_factory=list)

    @property
    def page_match(self) -> bool | None:
        return None if self.replica_pages is None else self.replica_pages == self.original_pages


def _alnum(text: str) -> Counter[str]:
    return Counter(c for c in text.casefold() if c.isalnum())


def _compile(version: DocumentVersion, tectonic: str) -> bytes:
    adapter = rendering.adapter_for(version)
    tex = adapter.render(version.tree, version.style).tex
    return compile_tex(
        tex, tectonic=tectonic, timeout_s=COMPILE_TIMEOUT_S, env=compile_env(),
        assets={**adapter.assets(version.style), **SUPPORT_ASSETS},
    ).pdf  # fmt: skip


def run_item(item_id: str, origin: str, path: Path, settings: Settings, images: bool) -> Result:
    res = Result(id=item_id, origin=origin)
    data = path.read_bytes()
    started = time.perf_counter()
    try:
        out: Outcome = assess(data, uuid4(), settings)
    except Exception as exc:  # noqa: BLE001 - the runner reports every crash, by type only
        res.crash = type(exc).__name__
        return res
    res.seconds = time.perf_counter() - started
    res.status, res.tier = out.status, out.tier
    res.original_pages = out.pages or 0
    if out.review:
        res.missing_lines = len(out.review.get("missing_lines") or [])
        res.missing_text = list(out.review.get("missing_lines") or [])
        res.notes = list(out.review.get("reasons") or [])
    if out.version is None:
        return res
    try:
        replica = _compile(out.version, settings.tectonic_bin)
    except (CompileFailed, UnsupportedStyle):
        res.notes.append("the replica did not compile")
        return res
    res.replica_pages = page_count(replica)
    original = read_pdf(data)
    page_text = "".join(ln.text for p in original.pages for ln in p.lines)
    if out.status == "ready":
        lost = _alnum(page_text) - _alnum(tree_text(out.version.tree))
        res.silent_loss = sum(lost.values())
    shown = "".join(ln.text for p in read_pdf(replica).pages for ln in p.lines)
    res.extra_text = sum(
        (_alnum(shown) - _alnum(page_text)).values()
    )  # a duplicate, or a number nobody wrote
    if images:
        before = render_pages(data, REPORT_DPI)
        after = render_pages(replica, REPORT_DPI)
        res.pages = [
            PagePair(
                png_bytes(before[n]) if n < len(before) else None,
                png_bytes(after[n]) if n < len(after) else None,
            )
            for n in range(max(len(before), len(after)))
        ]
    return res


def _items(manifest_path: Path) -> list[tuple[str, str, Path]]:
    manifest = load_manifest(manifest_path.resolve())
    root = manifest_path.resolve().parents[1]
    items = [(i.id, "synthetic", root / i.path) for i in manifest.items if i.origin == "synthetic"]
    if PRIVATE_DIR.is_dir():
        for n, pdf in enumerate(sorted(PRIVATE_DIR.glob("*.pdf")), start=1):
            items.append((f"real-{n:02d}", "real", pdf))
    return items


def _verdict(ok: bool) -> str:
    return "pass" if ok else "FAIL"


def summarise(results: Sequence[Result]) -> bool:
    """Print the Gate M2 table. Returns whether every computed gate passed."""
    total = len(results)
    crashes = [r for r in results if r.crash]
    loss = [r for r in results if r.silent_loss]
    extra = [r for r in results if r.extra_text]
    compared = [r for r in results if r.page_match is not None]
    matched = sum(bool(r.page_match) for r in compared)
    share = matched / len(compared) if compared else 0.0
    times = [r.seconds for r in results if not r.crash]
    p50 = statistics.median(times) if times else 0.0
    print(f"eval-replica: {total} items ({sum(r.origin == 'synthetic' for r in results)} synthetic,"
          f" {sum(r.origin == 'real' for r in results)} real)")  # fmt: skip
    for r in results:
        pages = f"{r.original_pages}/{'-' if r.replica_pages is None else r.replica_pages}"
        print(f"  {r.id:<22} {r.status:<12} tier={r.tier or '-':<2} pages={pages:<5}"
              f" missing_lines={r.missing_lines:<3} silent_loss={r.silent_loss:<3}"
              f" extra_text={r.extra_text:<3}"
              f" {r.seconds:5.1f}s" + (f"  CRASH {r.crash}" if r.crash else ""))  # fmt: skip
    print(f"status: {dict(Counter(r.status for r in results))}")
    print("Gate M2 (REVISED.md §8):")
    gates = [
        _verdict(not crashes), _verdict(not loss), _verdict(share >= PAGE_MATCH_MIN),
        _verdict(p50 <= INGEST_P50_MAX_S),
    ]  # fmt: skip
    print(f"  crashes             {len(crashes):<8} (must be 0)            {gates[0]}")
    print(f"  silent text loss    {len(loss):<8} (must be 0)            {gates[1]}")
    print(f"  page count match    {share:>6.0%}   (at least {PAGE_MATCH_MIN:.0%})       {gates[2]}")
    print(f"  ingest p50          {p50:>6.1f}s  (at most {INGEST_P50_MAX_S:g} s)      {gates[3]}")
    real_times = [r.seconds for r in results if r.origin == "real" and not r.crash]
    if real_times:
        print(f"  (real resumes only: p50 {statistics.median(real_times):.1f}s)")
    print(
        f"  extra text in replica  {len(extra)} item(s) (information: duplicates or invented text)"
    )
    print("  eyeball report      you judge: at least 7 of 10 acceptable")
    return all(g == "pass" for g in gates)


def write_report(results: Sequence[Result], show: int, path: Path) -> int:
    real = [r for r in results if r.origin == "real" and r.pages]
    pool = real or [r for r in results if r.pages]
    chosen = pool[:show]
    items = [
        ReportItem(
            r.id,
            r.status,
            r.original_pages,
            r.replica_pages,
            missing=r.missing_text[:50],
            notes=r.notes,
            pages=r.pages,
        )
        for r in chosen
    ]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(items, "Gate M2: original vs replica"), encoding="utf-8")
    return len(items)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Replica eval (Gate M2).")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--report", type=Path, default=REPORT_PATH)
    parser.add_argument("--show", type=int, default=SHOW_DEFAULT, help="items in the HTML report")
    parser.add_argument("--no-images", action="store_true", help="leave page images out")
    parser.add_argument("--limit", type=int, default=0, help="run only the first N items")
    parser.add_argument("--validate-only", action="store_true", help="check the manifest and stop")
    args = parser.parse_args(argv)
    if not args.manifest.is_file():
        print(f"eval-replica: manifest not found: {args.manifest}")
        return 2
    try:
        items = _items(args.manifest)
    except CorpusError as exc:
        for problem in exc.problems:
            print(f"eval-replica: invalid corpus: {problem}")
        return 1
    if args.validate_only:
        print(f"eval-replica: manifest valid ({len(items)} items); metrics are computed locally")
        return 0
    tectonic = shutil.which("tectonic")
    if tectonic is None:
        # Nothing can be computed here. The sentinel (`.github/scripts/run-eval.sh`) makes CI report
        # this as NOT RUN rather than as a passed gate, as before.
        print("eval-replica: NOT IMPLEMENTED (tectonic is not on PATH here: nothing was run)")
        return 0
    settings = Settings(_env_file=None, tectonic_bin=tectonic)
    if args.limit:
        items = items[: args.limit]
    results = [
        run_item(i, origin, path, settings, images=not args.no_images) for i, origin, path in items
    ]
    ok = summarise(results)
    if not args.no_images:
        shown = write_report(results, args.show, args.report)
        print(f"report: {args.report} ({shown} items)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
