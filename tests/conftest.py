from __future__ import annotations

import os

import pytest
from sqlalchemy import text

from app import create_app
from app.config import Settings
from app.extensions import db

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://finance:finance@localhost:5433/finance_test",
)
TEST_PASSWORD_HASH = (
    "scrypt:32768:8:1$lkkcawF69INetzYk$"
    "e01db722c8e6e5ad3094b46ae64a9f3045c00b64f5a96ed9d43a7ca8db3bc8fcb9dae5ba3309ed2e7eac0aaac0d5d5c540e56cdc073d7e3a94f4b0b28fbb0018"
)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        secret_key="test-secret",
        database_url=TEST_DATABASE_URL,
        app_username="test",
        app_password_hash=TEST_PASSWORD_HASH,
        session_cookie_secure=False,
    )


@pytest.fixture(scope="session")
def app(settings: Settings):
    application = create_app(settings)
    application.config["WTF_CSRF_ENABLED"] = False
    with application.app_context():
        db.drop_all()
        db.create_all()
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture(autouse=True)
def clean_db(app):
    with app.app_context():
        db.session.execute(text("TRUNCATE movements, budgets, categories CASCADE"))
        db.session.commit()
        app.extensions["login_rate_limiter"].clear()
    yield


@pytest.fixture
def ctx(app):
    with app.app_context():
        yield


@pytest.fixture
def client(app):
    return app.test_client()
