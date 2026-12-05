"""A template switch keeps how each section's entry rows are arranged (D-83): the arrangement is
the user's content layout; only the look comes from the template."""

from typing import Any

from shortlist.adapters.generic.params import GenericParams, layout_of
from shortlist.adapters.generic.presets import preset_style
from shortlist.adapters.jakes.params import JakesParams
from shortlist.docmodel.apply import apply_studio_ops
from shortlist.docmodel.models import StyleSpec
from tests.docmodel_fixtures import id_factory, version
from tests.unit.test_docmodel_studio_ops import s

PROJECT_ROWS: list[dict[str, Any]] = [
    {"left": {"fields": ["title"]}, "right": {"fields": ["items"]}},
    {"left": {"fields": ["subtitle"]}, "right": {"fields": ["location"]}},
]


def generic_style(params: dict[str, Any]) -> StyleSpec:
    return preset_style("modern_sans").model_copy(update={"adapter_params": params})


def test_a_generic_base_keeps_its_rows() -> None:
    base = generic_style({"entry_rows": {"projects": PROJECT_ROWS}, "header_lines": [1, 2]})
    kept = GenericParams.model_validate(layout_of(base))
    rows = kept.entry_rows["projects"]
    assert [r.left.fields for r in rows] == [["title"], ["subtitle"]]
    assert rows[0].right is not None
    assert rows[0].right.fields == ["items"]
    assert kept.header_lines == [1, 2]


def test_a_jakes_base_keeps_jakes_row_defaults() -> None:
    base = preset_style("classic_serif").model_copy(update={"adapter": "jakes"})
    kept = GenericParams.model_validate(layout_of(base))
    assert set(kept.entry_rows) == set(JakesParams().entry_rows)


def test_a_base_with_no_layout_gives_the_template_its_own() -> None:
    assert layout_of(generic_style({})) == {}


def _with_rows(adapter: str) -> Any:
    v = version()
    style = v.style.model_copy(
        update={"adapter": adapter, "adapter_params": {"entry_rows": {"projects": PROJECT_ROWS}}}
    )
    return v.model_copy(update={"style": style})


def test_switching_to_generic_in_the_studio_keeps_the_rows() -> None:
    op = s(op="set_adapter", adapter="generic")
    switched = apply_studio_ops(_with_rows("generic"), [op], new_id=id_factory("n"))
    kept = GenericParams.model_validate(switched.style.adapter_params)
    assert [r.left.fields for r in kept.entry_rows["projects"]] == [["title"], ["subtitle"]]


def test_switching_to_jakes_in_the_studio_uses_jakes_own_rows() -> None:
    op = s(op="set_adapter", adapter="jakes")
    switched = apply_studio_ops(_with_rows("generic"), [op], new_id=id_factory("n"))
    assert switched.style.adapter_params == {}  # Jake's fixed layouts (a one-row project)
