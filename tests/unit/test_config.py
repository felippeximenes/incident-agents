import os
from pathlib import Path

import pytest

from incident_agents.config import ConfigError, load_database_settings, load_settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in list(os.environ):
        if name.startswith(("OPENAI_", "POSTGRES_")):
            monkeypatch.delenv(name)


def test_reads_env_file_and_hides_the_key(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("# comment\nOPENAI_API_KEY='secret'\n", encoding="utf-8")
    settings = load_settings(path)
    assert settings.openai_api_key.get_secret_value() == "secret"
    assert "secret" not in repr(settings)


def test_environment_variable_wins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / ".env"
    path.write_text("OPENAI_API_KEY=file\n", encoding="utf-8")
    monkeypatch.setenv("OPENAI_API_KEY", "variable")
    assert load_settings(path).openai_api_key.get_secret_value() == "variable"


def test_missing_key_says_what_to_do(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match=r"\.env"):
        load_settings(tmp_path / ".env")


def test_database_settings(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text("POSTGRES_USER=u\nPOSTGRES_PASSWORD=hidden\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="POSTGRES_DB is empty"):
        load_database_settings(path)
    path.write_text(path.read_text() + "POSTGRES_DB=d\nPOSTGRES_PORT=5433\n", encoding="utf-8")
    settings = load_database_settings(path)
    assert (settings.host, settings.port, settings.name) == ("127.0.0.1", 5433, "d")
    assert "hidden" not in repr(settings)
