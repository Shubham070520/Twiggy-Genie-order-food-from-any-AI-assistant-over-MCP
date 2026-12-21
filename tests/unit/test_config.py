import pytest
from pydantic import SecretStr

from twiggy.config import ConfigError, Settings, load_settings

VALID = {
    "DATABASE_URL": "postgresql://user:s3cret@localhost:5432/app",
    "PUBLIC_URL": "http://localhost:3000",
}


@pytest.fixture
def load(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    def _load(**changes: str | None) -> Settings:
        for name in Settings.model_fields:
            monkeypatch.delenv(name.upper(), raising=False)
        for name, value in {**VALID, **changes}.items():
            if value is not None:
                monkeypatch.setenv(name, value)
        return load_settings(env_file=None)

    return _load


def test_defaults(load) -> None:  # type: ignore[no-untyped-def]
    settings = load()
    assert settings.port == 3000
    assert settings.confirmation_ttl_seconds == 600
    assert settings.high_value_threshold == 2000
    assert settings.speed_kmph == 20
    assert settings.sim_speed == 1


@pytest.mark.parametrize("name", ["DATABASE_URL", "PUBLIC_URL"])
def test_cfg_01_names_a_missing_variable(load, name: str) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ConfigError, match=f"{name} is missing"):
        load(**{name: None})


def test_cfg_01_lists_every_problem_without_values(load) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ConfigError) as caught:
        load(DATABASE_URL="mysql://user:s3cret@host/app", PUBLIC_URL="nonsense")
    message = str(caught.value)
    assert "DATABASE_URL is invalid" in message
    assert "PUBLIC_URL is invalid" in message
    assert "s3cret" not in message
    assert caught.value.__context__ is None


@pytest.mark.parametrize("name", ["SIM_SPEED", "SPEED_KMPH"])
@pytest.mark.parametrize("value", ["0", "-1", "fast", "", "inf", "nan"])
def test_cfg_02_rejects_unusable_speeds(load, name: str, value: str) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ConfigError, match=f"{name} is invalid"):
        load(**{name: value})


@pytest.mark.parametrize("value", ["", " ", "0", "-2000", "2,000", "none", "1999.5"])
def test_cfg_03_rejects_an_unusable_threshold(load, value: str) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ConfigError, match="HIGH_VALUE_THRESHOLD is invalid"):
        load(HIGH_VALUE_THRESHOLD=value)


def test_cfg_04_starts_without_an_openrouter_key(load) -> None:  # type: ignore[no-untyped-def]
    assert not load().chat_enabled
    assert not load(OPENROUTER_API_KEY="", LLM_MODEL="some/model").chat_enabled
    assert not load(OPENROUTER_API_KEY="key", LLM_MODEL="").chat_enabled
    assert load(OPENROUTER_API_KEY="key", LLM_MODEL="some/model").chat_enabled


def test_secrets_are_hidden_when_settings_are_printed(load) -> None:  # type: ignore[no-untyped-def]
    settings = load(OPENROUTER_API_KEY="k3y-value")
    assert settings.openrouter_api_key == SecretStr("k3y-value")
    assert "s3cret" not in repr(settings)
    assert "k3y-value" not in repr(settings)
