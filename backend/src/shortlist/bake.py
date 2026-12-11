"""Bake Tectonic's bundle cache for the compiler image (infra/compiler.Dockerfile, D-84).

The image compiles with `--only-cached` (no network), so its cache must hold every file a real
job can load. This compiles, through the compile worker's own path (scan, layout marks, fonts,
support files):

- the trivial warm-up document and one that loads every allowed package (compile/warmup.py);
- every `*.tree.json` + `*.style.json` pair in `--documents` (the synthetic replica corpus, which
  covers all bundled font families and Jake's template);
- the first of those trees with each generic preset.

The image build runs it twice: online to fill the cache, then with `TECTONIC_ONLY_CACHED=1` to
prove the cache is complete. Every document is synthetic, so Tectonic's messages may be logged.
"""

import argparse
import shutil
from collections.abc import Iterator, Sequence
from pathlib import Path

from shortlist.adapters.generic.presets import preset_style, presets
from shortlist.compile.tectonic import CompileFailed
from shortlist.compile.warmup import WARMUP_TIMEOUT_S, packages, trivial
from shortlist.compile.worker import compile_document
from shortlist.config import Settings, get_settings
from shortlist.docmodel.models import ContentTree, StyleSpec
from shortlist.logs import configure_logging, get_logger
from shortlist.rendering import ADAPTERS, font_families

log = get_logger(__name__)


def pairs(directory: Path) -> Iterator[tuple[str, ContentTree, StyleSpec]]:
    for tree_path in sorted(directory.glob("*.tree.json")):
        name = tree_path.name.removesuffix(".tree.json")
        style_path = tree_path.with_name(f"{name}.style.json")
        if style_path.is_file():
            tree = ContentTree.model_validate_json(tree_path.read_text(encoding="utf-8"))
            style = StyleSpec.model_validate_json(style_path.read_text(encoding="utf-8"))
            yield name, tree, style


def documents(directory: Path) -> Iterator[tuple[str, ContentTree, StyleSpec]]:
    """Each pair with its own style, then the first tree with every generic preset."""
    first: ContentTree | None = None
    for name, tree, style in pairs(directory):
        first = first or tree
        yield name, tree, style
    if first is None:
        raise ValueError(f"no *.tree.json + *.style.json pairs in {directory}")
    for preset_id in sorted(presets()):
        yield f"preset:{preset_id}", first, preset_style(preset_id)


def compile_one(tree: ContentTree, style: StyleSpec, settings: Settings) -> None:
    rendered = ADAPTERS[style.adapter].render(tree, style)
    compile_document(rendered.tex, rendered.spans, font_families(style), settings)


def bake(directory: Path, settings: Settings) -> int:
    """How many documents compiled; raises CompileFailed (synthetic: safe to log) on the first
    that doesn't."""
    count = 0
    for name, tree, style in documents(directory):
        try:
            compile_one(tree, style, settings)
        except CompileFailed as exc:
            log.error("bake.failed", document=name, error=str(exc), stderr_tail=exc.log_tail)
            raise
        count += 1
    return count


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fill Tectonic's cache for the compiler image.")
    parser.add_argument("--documents", type=Path, required=True, help="tree/style JSON pairs")
    args = parser.parse_args(argv)
    configure_logging()
    settings = get_settings()
    tectonic = shutil.which(settings.tectonic_bin)
    if tectonic is None:
        log.error("tectonic.not_found", tectonic_bin=settings.tectonic_bin)
        return 1
    settings = settings.model_copy(
        update={"tectonic_bin": tectonic, "compile_timeout_s": WARMUP_TIMEOUT_S}
    )
    if not trivial(tectonic, settings) or not packages(tectonic, settings):
        return 1
    try:
        count = bake(args.documents, settings)
    except CompileFailed:
        return 1
    log.info("bake.ok", documents=count, only_cached=settings.tectonic_only_cached)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
