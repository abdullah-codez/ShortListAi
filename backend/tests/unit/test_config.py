import pytest

from shortlist.config import ConfigError, Settings


def test_missing_database_url_fails_loudly() -> None:
    settings = Settings(_env_file=None, database_url=None)
    with pytest.raises(ConfigError, match="DATABASE_URL"):
        settings.require_database_url()


def test_database_url_is_returned_when_set() -> None:
    settings = Settings(_env_file=None, database_url="postgresql://u:p@h:5432/d")
    assert settings.require_database_url() == "postgresql://u:p@h:5432/d"


def test_reads_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TECTONIC_BIN", "/opt/tectonic")
    assert Settings(_env_file=None).tectonic_bin == "/opt/tectonic"
