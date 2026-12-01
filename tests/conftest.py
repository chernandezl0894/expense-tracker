from __future__ import annotations

import os

import pytest
from flask import Blueprint
from sqlalchemy import text

from app import create_app
from app.config import Settings
from app.extensions import db

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://finance:finance@localhost:5433/finance_test",
)


@pytest.fixture(scope="session")
def settings() -> Settings:
    return Settings(
        secret_key="test-secret",
        database_url=TEST_DATABASE_URL,
        app_username="test",
        app_password_hash="scrypt:test",
        session_cookie_secure=False,
    )


@pytest.fixture(scope="session")
def app(settings: Settings):
    application = create_app(settings)
    with application.app_context():
        db.drop_all()
        db.create_all()

    auth = Blueprint("auth", __name__)

    @auth.get("/login")
    def login():
        return "login"

    application.register_blueprint(auth)
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture(autouse=True)
def clean_db(app):
    with app.app_context():
        db.session.execute(text("TRUNCATE movements, budgets, categories CASCADE"))
        db.session.commit()
    yield


@pytest.fixture
def ctx(app):
    with app.app_context():
        yield


@pytest.fixture
def client(app):
    return app.test_client()
