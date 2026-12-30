"""Settings from environment variables or the local .env file. Variables take precedence."""

import os
from pathlib import Path

from pydantic import BaseModel, SecretStr

PROJECT_ROOT = Path(__file__).parents[2]
ENV_FILE = PROJECT_ROOT / ".env"


class ConfigError(Exception):
    """The configuration is missing something the user has to provide."""


class DatabaseSettings(BaseModel):
    host: str
    port: int
    user: str
    password: SecretStr
    name: str


class Settings(BaseModel):
    openai_api_key: SecretStr  # SecretStr prints as ***, so the key cannot leak into logs.
    openai_model: str


def read_env_file(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    lines = (line.strip() for line in path.read_text(encoding="utf-8-sig").splitlines())
    pairs = (line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))
    return {name.strip(): value.strip().strip("\"'") for name, value in pairs}


def _read_values(env_file: Path) -> dict[str, str]:
    variables = {name: value for name, value in os.environ.items() if value}
    return read_env_file(env_file) | variables


def load_settings(env_file: Path = ENV_FILE) -> Settings:
    values = _read_values(env_file)
    if not (key := values.get("OPENAI_API_KEY")):
        raise ConfigError("OPENAI_API_KEY is empty. Fill it in the .env file.")
    return Settings(
        openai_api_key=SecretStr(key), openai_model=values.get("OPENAI_MODEL") or "gpt-6-luna"
    )


def load_database_settings(env_file: Path = ENV_FILE) -> DatabaseSettings:
    values = _read_values(env_file)
    try:
        return DatabaseSettings(
            host=values.get("POSTGRES_HOST", "127.0.0.1"),
            port=int(values.get("POSTGRES_PORT", "5432")),
            user=values["POSTGRES_USER"],
            password=SecretStr(values["POSTGRES_PASSWORD"]),
            name=values["POSTGRES_DB"],
        )
    except KeyError as error:
        raise ConfigError(f"{error.args[0]} is empty. Copy .env.example to .env.") from error
