from __future__ import annotations

import os
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class ConfigError(RuntimeError):
    """La configuración de entorno está incompleta o es inválida."""

    def __init__(self, problems: list[str]) -> None:
        self.problems = problems
        super().__init__("Configuración inválida: " + "; ".join(problems))


@dataclass(frozen=True)
class Settings:
    secret_key: str
    database_url: str
    app_username: str
    app_password_hash: str
    timezone: str = "America/Lima"
    log_level: str = "INFO"
    session_cookie_secure: bool = True

    def __post_init__(self) -> None:
        problems: list[str] = []
        if not self.secret_key.strip():
            problems.append("SECRET_KEY vacía")
        if not self.database_url.strip():
            problems.append("DATABASE_URL vacía")
        if not self.app_username.strip():
            problems.append("APP_USERNAME vacía")
        if not self.app_password_hash.strip():
            problems.append("APP_PASSWORD_HASH vacía")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            problems.append(f"APP_TIMEZONE inválida: {self.timezone}")
        if self.log_level.upper() not in LOG_LEVELS:
            problems.append(f"LOG_LEVEL inválido: {self.log_level}")
        if problems:
            raise ConfigError(problems)

    @classmethod
    def from_env(cls, env: dict[str, str] | os._Environ[str] | None = None) -> Settings:
        source = os.environ if env is None else env
        required = ("SECRET_KEY", "DATABASE_URL", "APP_USERNAME", "APP_PASSWORD_HASH")
        missing = [f"falta {name}" for name in sorted(required) if not source.get(name, "").strip()]
        if missing:
            raise ConfigError(missing)
        return cls(
            secret_key=source["SECRET_KEY"],
            database_url=source["DATABASE_URL"],
            app_username=source["APP_USERNAME"],
            app_password_hash=source["APP_PASSWORD_HASH"],
            timezone=source.get("APP_TIMEZONE", "America/Lima").strip(),
            log_level=source.get("LOG_LEVEL", "INFO").strip().upper(),
            session_cookie_secure=_as_bool(source.get("SESSION_COOKIE_SECURE", "true")),
        )


def _as_bool(raw: str) -> bool:
    return raw.strip().lower() not in {"0", "false", "no", "off"}
