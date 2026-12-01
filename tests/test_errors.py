from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError

from app.config import ConfigError, Settings
from app.shared.errors import (
    ConflictError,
    DomainError,
    NotFoundError,
    ValidationError,
    translate_integrity_error,
)


@pytest.mark.parametrize("error_class", [ValidationError, ConflictError, NotFoundError])
def test_domain_error_hierarchy(error_class: type[DomainError]) -> None:
    error = error_class("mensaje", field="name")
    assert isinstance(error, DomainError)
    assert error.message == "mensaje"
    assert error.field == "name"
    assert str(error) == "mensaje"


def test_settings_rejects_empty_values() -> None:
    with pytest.raises(ConfigError) as excinfo:
        Settings(secret_key="", database_url="", app_username="", app_password_hash="")
    assert len(excinfo.value.problems) == 4


class _FakePgError(Exception):
    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


def _integrity_error(sqlstate: str) -> IntegrityError:
    return IntegrityError("statement", {}, _FakePgError(sqlstate))


def test_translate_foreign_key_to_validation_error() -> None:
    error = translate_integrity_error(_integrity_error("23503"), context="movement")
    assert isinstance(error, ValidationError)
    assert error.field == "category_id"


def test_translate_foreign_key_on_category_delete_to_conflict() -> None:
    error = translate_integrity_error(_integrity_error("23503"), context="category_delete")
    assert isinstance(error, ConflictError)


def test_translate_unique_violation_to_conflict() -> None:
    error = translate_integrity_error(_integrity_error("23505"), context="category_create")
    assert isinstance(error, ConflictError)


def test_translate_invalid_text_representation() -> None:
    error = translate_integrity_error(_integrity_error("22P02"), context="budget")
    assert isinstance(error, ValidationError)


def test_translate_unknown_sqlstate_returns_none() -> None:
    assert translate_integrity_error(_integrity_error("XX000"), context="budget") is None
