from __future__ import annotations

import pytest

from app.config import ConfigError, Settings


def _env(**overrides: str) -> dict[str, str]:
    base = {
        "SECRET_KEY": "secret",
        "DATABASE_URL": "postgresql+psycopg://finance:finance@db:5432/finance",
        "APP_USERNAME": "cristhian",
        "APP_PASSWORD_HASH": "hash",
    }
    base.update(overrides)
    return base


def test_from_env_valid() -> None:
    settings = Settings.from_env(_env(APP_TIMEZONE="America/Lima", SESSION_COOKIE_SECURE="false"))
    assert settings.app_username == "cristhian"
    assert settings.session_cookie_secure is False
    assert settings.log_level == "INFO"


def test_from_env_lists_all_missing_vars() -> None:
    with pytest.raises(ConfigError) as excinfo:
        Settings.from_env({})
    assert excinfo.value.problems == [
        "falta APP_PASSWORD_HASH",
        "falta APP_USERNAME",
        "falta DATABASE_URL",
        "falta SECRET_KEY",
    ]


def test_from_env_rejects_invalid_timezone() -> None:
    with pytest.raises(ConfigError):
        Settings.from_env(_env(APP_TIMEZONE="Marte/Olympus"))


def test_from_env_rejects_invalid_log_level() -> None:
    with pytest.raises(ConfigError):
        Settings.from_env(_env(LOG_LEVEL="LOUD"))


@pytest.mark.parametrize(
    ("raw", "expected"), [("true", True), ("1", True), ("false", False), ("0", False), ("no", False)]
)
def test_session_cookie_secure_parsing(raw: str, expected: bool) -> None:
    settings = Settings.from_env(_env(SESSION_COOKIE_SECURE=raw))
    assert settings.session_cookie_secure is expected
