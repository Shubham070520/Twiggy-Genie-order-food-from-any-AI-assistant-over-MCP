"""Settings from environment variables, checked once at startup."""

from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, Field, SecretStr, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


def _postgres_url(value: SecretStr) -> SecretStr:
    if urlsplit(value.get_secret_value()).scheme not in {"postgres", "postgresql"}:
        raise ValueError("not a Postgres URL")
    return value


def _web_url(value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme not in {"http", "https"} or not parts.netloc:
        raise ValueError("not a web URL")
    return value


PositiveInt = Annotated[int, Field(gt=0)]
PositiveFloat = Annotated[float, Field(gt=0, allow_inf_nan=False)]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    port: Annotated[int, Field(ge=1, le=65535)] = 3000
    log_level: Literal["debug", "info", "warning", "error"] = "info"

    database_url: Annotated[SecretStr, AfterValidator(_postgres_url)]
    public_url: Annotated[str, AfterValidator(_web_url)]

    openrouter_api_key: SecretStr = SecretStr("")
    llm_model: str = ""

    confirmation_ttl_seconds: PositiveInt = 600
    high_value_threshold: PositiveInt = 2000
    speed_kmph: PositiveFloat = 20
    sim_speed: PositiveFloat = 1

    @property
    def chat_enabled(self) -> bool:
        """Chat needs a key and a model. The API and MCP server run without them."""
        return bool(self.openrouter_api_key.get_secret_value().strip() and self.llm_model.strip())


_EXPECTED = {
    "app_env": "development, test or production",
    "port": "a port number",
    "log_level": "debug, info, warning or error",
    "database_url": "a postgresql:// URL",
    "public_url": "an http:// or https:// URL",
    "confirmation_ttl_seconds": "a whole number above 0",
    "high_value_threshold": "a whole number above 0",
    "speed_kmph": "a number above 0",
    "sim_speed": "a number above 0",
}


class ConfigError(Exception):
    """Lists the variables that need fixing, but never their values."""


def load_settings(env_file: Path | None = Path(".env")) -> Settings:
    try:
        return Settings(_env_file=env_file)
    except ValidationError as error:
        problems = {str(e["loc"][0]): e["type"] for e in error.errors(include_input=False)}
    lines = [
        f"  {name.upper()} is {'missing' if kind == 'missing' else 'invalid'}; "
        f"expected {_EXPECTED.get(name, 'text')}"
        for name, kind in problems.items()
    ]
    # Raised outside the except block so the original error, which holds values, is not chained.
    raise ConfigError("Invalid configuration:\n" + "\n".join(lines))
