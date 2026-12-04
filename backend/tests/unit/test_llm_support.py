"""Prompt loading, cost, budget, profiles and the fake port (M2-T4)."""

from datetime import UTC, datetime
from pathlib import Path

import pytest

from shortlist.llm.budget import Budget
from shortlist.llm.cost import call_cost, is_peak, prices
from shortlist.llm.errors import BudgetExceeded
from shortlist.llm.fake import FakeModelPort
from shortlist.llm.port import PromptRef, RunCtx
from shortlist.llm.profiles import profile_for
from shortlist.llm.prompts import PromptError, load_prompt
from shortlist.replica.roles import RoleLabels
from tests.aio import sync

HARD_RULES = (
    "Use only the provided facts. If a claim isn't supported by a cited fact id, don't write it.",
    "Never output names, companies, titles, dates or degrees except as they appear in the facts.",
    "Never output LaTeX.",
    "Output JSON matching the schema, and nothing else.",
)


# ------------------------------------------------------------------ prompts


def test_the_replica_roles_prompt_loads_and_holds_the_hard_rules_verbatim() -> None:
    p = load_prompt(PromptRef(name="replica_roles"))
    assert (p.name, p.version, p.role, p.schema_name) == (
        "replica_roles",
        1,
        "extract",
        "RoleLabels",
    )
    assert p.inputs == ["lines", "ask"]
    for rule in HARD_RULES:
        assert rule in p.text


def test_inputs_must_match_the_declaration() -> None:
    p = load_prompt(PromptRef(name="replica_roles"))
    assert p.render({"lines": "a", "ask": "1"}).startswith("[lines]\na\n\n[ask]\n1")
    with pytest.raises(PromptError):
        p.render({"lines": "a"})


def _write(d: Path, name: str, version: int) -> None:
    (d / f"{name}.v{version}.md").write_text(
        f"---\nname: {name}\nversion: {version}\nrole: extract\nschema: X\ninputs: [a]\n"
        f"max_output_tokens: 10\n---\nbody v{version}\n",
        encoding="utf-8",
    )


def test_the_highest_version_wins_and_an_explicit_one_is_honoured(tmp_path: Path) -> None:
    _write(tmp_path, "thing", 1)
    _write(tmp_path, "thing", 2)
    assert load_prompt(PromptRef(name="thing"), tmp_path).version == 2
    assert load_prompt(PromptRef(name="thing", version=1), tmp_path).text == "body v1"
    with pytest.raises(PromptError, match="no version 3"):
        load_prompt(PromptRef(name="thing", version=3), tmp_path)
    with pytest.raises(PromptError, match="no prompt file"):
        load_prompt(PromptRef(name="other"), tmp_path)


def test_a_file_whose_front_matter_disagrees_with_its_name_is_refused(tmp_path: Path) -> None:
    (tmp_path / "thing.v1.md").write_text(
        "---\nname: other\nversion: 1\nrole: extract\nschema: X\ninputs: []\n"
        "max_output_tokens: 1\n---\nx\n",
        encoding="utf-8",
    )
    with pytest.raises(PromptError, match="doesn't match"):
        load_prompt(PromptRef(name="thing"), tmp_path)


# ------------------------------------------------------------------ cost


def test_prices_come_from_the_file_and_match_the_docs_page() -> None:
    table = prices()
    assert table.models["deepseek-flash"].out == 1.20
    assert table.models["deepseek-v4-pro"].in_miss == 1.32
    assert table.source_url.startswith("https://api-docs.deepseek.com")


def test_peak_costs_double_off_peak() -> None:
    peak = datetime(2026, 12, 2, 7, 0, tzinfo=UTC)  # a Wednesday, 07:00 UTC
    off = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
    weekend = datetime(2026, 12, 5, 7, 0, tzinfo=UTC)
    assert is_peak(peak)
    assert not is_peak(off)
    assert not is_peak(weekend)
    kw = {"tokens_hit": 0, "tokens_miss": 1_000_000, "tokens_out": 0}
    assert call_cost("deepseek-flash", at=peak, **kw) == 0.30
    assert call_cost("deepseek-flash", at=off, **kw) == 0.15


def test_an_unpriced_model_is_an_error() -> None:
    with pytest.raises(KeyError):
        call_cost("some-model", tokens_hit=1, tokens_miss=1, tokens_out=1)


def test_profiles() -> None:
    assert profile_for("deepseek-flash").vision
    assert not profile_for("deepseek-v4-pro").vision
    with pytest.raises(KeyError):
        profile_for("nope")


# ------------------------------------------------------------------ budget and fake


def test_budget_limits_match_the_docs() -> None:
    b = Budget.ingest()
    assert (b.max_calls, b.max_output_tokens, b.max_cost_usd) == (4, 12_000, 0.03)
    t = Budget.tailor()
    assert (t.max_calls, t.max_output_tokens, t.max_cost_usd) == (10, 20_000, 0.15)


def test_budget_refuses_the_call_that_would_exceed_a_limit() -> None:
    b = Budget(max_calls=2, max_output_tokens=100, max_cost_usd=0.01)
    b.check(60)
    b.charge(60, 0.001)
    with pytest.raises(BudgetExceeded, match="output tokens"):
        b.check(60)
    b.check(40)
    b.charge(40, 0.02)
    with pytest.raises(BudgetExceeded, match="calls"):
        b.check(1)


@sync
async def test_the_fake_port_returns_scripted_output_and_records_the_request() -> None:
    fake = FakeModelPort([RoleLabels(labels={1: "bullet"})])
    out = await fake.structured(
        "extract", PromptRef(name="replica_roles"), {"lines": "x", "ask": "1"}, RoleLabels,
        images=[b"png"], run=RunCtx(),
    )  # fmt: skip
    assert out.labels == {1: "bullet"}
    assert fake.calls[0].images == 1
    assert fake.calls[0].inputs == {"lines": "x", "ask": "1"}
    with pytest.raises(AssertionError, match="more calls"):
        await fake.structured(
            "extract", PromptRef(name="replica_roles"), {}, RoleLabels, run=RunCtx()
        )
