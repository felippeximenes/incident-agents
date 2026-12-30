from pathlib import Path

import pytest

from incident_agents.config import ConfigError, load_settings


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)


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
