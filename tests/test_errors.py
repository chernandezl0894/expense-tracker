from __future__ import annotations

import pytest

from app.config import ConfigError, Settings
from app.shared.errors import ConflictError, DomainError, NotFoundError, ValidationError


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
