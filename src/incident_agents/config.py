"""Settings from environment variables or the local .env file. Variables take precedence."""

import os
from pathlib import Path

from pydantic import BaseModel, SecretStr

PROJECT_ROOT = Path(__file__).parents[2]


class ConfigError(Exception):
    """The configuration is missing something the user has to provide."""


class Settings(BaseModel):
    openai_api_key: SecretStr  # SecretStr prints as ***, so the key cannot leak into logs.
    openai_model: str


def read_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    lines = (line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines())
    pairs = (line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))
    return {name.strip(): value.strip().strip("\"'") for name, value in pairs}


def load_settings(env_file: Path = PROJECT_ROOT / ".env") -> Settings:
    file_values = read_env_file(env_file)

    def get(name: str) -> str:
        return os.environ.get(name) or file_values.get(name, "")

    if not (key := get("OPENAI_API_KEY")):
        raise ConfigError("OPENAI_API_KEY is empty. Fill it in the .env file.")
    return Settings(openai_api_key=SecretStr(key), openai_model=get("OPENAI_MODEL") or "gpt-6-luna")
