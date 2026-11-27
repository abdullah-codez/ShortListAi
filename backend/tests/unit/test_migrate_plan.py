from pathlib import Path

import pytest

from shortlist.store.migrate import MigrationError, discover, plan


def _write(d: Path, name: str, body: str = "select 1;") -> None:
    (d / name).write_text(body, encoding="utf-8")


def test_discover_sorts_by_version_and_ignores_dotfiles(tmp_path: Path) -> None:
    _write(tmp_path, "20260102000000_second.sql")
    _write(tmp_path, "20260101000000_first.sql")
    _write(tmp_path, ".gitkeep", "")
    found = discover(tmp_path)
    assert [m.name for m in found] == ["first", "second"]


def test_discover_empty_directory(tmp_path: Path) -> None:
    assert discover(tmp_path) == []


@pytest.mark.parametrize("bad", ["2026_init.sql", "20260101000000_Init.sql", "notes.txt"])
def test_discover_rejects_bad_names(tmp_path: Path, bad: str) -> None:
    _write(tmp_path, bad)
    with pytest.raises(MigrationError, match="unexpected entry"):
        discover(tmp_path)


def test_discover_rejects_duplicate_versions(tmp_path: Path) -> None:
    _write(tmp_path, "20260101000000_a.sql")
    _write(tmp_path, "20260101000000_b.sql")
    with pytest.raises(MigrationError, match="duplicate"):
        discover(tmp_path)


def test_discover_missing_directory(tmp_path: Path) -> None:
    with pytest.raises(MigrationError, match="not found"):
        discover(tmp_path / "nope")


def test_plan_returns_only_pending(tmp_path: Path) -> None:
    _write(tmp_path, "20260101000000_a.sql")
    _write(tmp_path, "20260102000000_b.sql")
    a, b = discover(tmp_path)
    assert plan([a, b], {a.version: a.checksum}) == [b]


def test_plan_rejects_edited_applied_migration(tmp_path: Path) -> None:
    _write(tmp_path, "20260101000000_a.sql")
    (a,) = discover(tmp_path)
    with pytest.raises(MigrationError, match="edited after being applied"):
        plan([a], {a.version: "0" * 64})


def test_plan_rejects_missing_applied_file(tmp_path: Path) -> None:
    with pytest.raises(MigrationError, match="missing"):
        plan([], {"20260101000000": "x"})


def test_plan_rejects_out_of_order_pending(tmp_path: Path) -> None:
    _write(tmp_path, "20260101000000_old.sql")
    _write(tmp_path, "20260105000000_new.sql")
    old, new = discover(tmp_path)
    with pytest.raises(MigrationError, match="older than applied"):
        plan([old, new], {new.version: new.checksum})
