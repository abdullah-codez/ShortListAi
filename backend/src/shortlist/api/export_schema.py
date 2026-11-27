"""Export the JSON Schema of every API-facing Pydantic model (`make types`).

`web` turns the output into `web/src/api/types.gen.ts` with json-schema-to-typescript (D-37).
Models are registered in `EXPORTED_MODELS` as they land (the error envelope first, then
M1-T1 onwards). Output is
deterministic (sorted keys) so regenerating without model changes yields no diff.
"""

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

from shortlist.api.errors import ErrorEnvelope
from shortlist.api.schemas import DocumentPatch
from shortlist.docmodel.models import DocumentVersion, EditOp
from shortlist.store.payloads import LayoutMap

SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
SCHEMA_TITLE = "ShortlistApi"

EXPORTED_MODELS: tuple[type[BaseModel], ...] = (
    ErrorEnvelope,
    DocumentVersion,
    EditOp,
    DocumentPatch,
    LayoutMap,
)


def build_schema(models: Sequence[type[BaseModel]]) -> dict[str, Any]:
    defs: dict[str, Any] = {}
    if models:
        _, top = models_json_schema(
            [(m, "serialization") for m in models], ref_template="#/$defs/{model}"
        )
        defs = top.get("$defs", {})
    return {"$schema": SCHEMA_DIALECT, "title": SCHEMA_TITLE, "$defs": defs}


def write_schema(path: Path, models: Sequence[type[BaseModel]] = EXPORTED_MODELS) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(build_schema(models), indent=2, sort_keys=True) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="where to write schema.json")
    args = parser.parse_args(argv)
    write_schema(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
