from __future__ import annotations

import pytest

from app import create_app
from app.config import Settings


@pytest.fixture
def settings() -> Settings:
    return Settings(
        secret_key="test-secret",
        database_url="postgresql+psycopg://finance:finance@localhost:5433/finance_test",
        app_username="test",
        app_password_hash="scrypt:test",
        session_cookie_secure=False,
    )


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    return app.test_client()
