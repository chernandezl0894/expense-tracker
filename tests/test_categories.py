from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from structlog.testing import capture_logs

from app.budgets.models import Budget
from app.categories.service import CategoryForm, CategoryService
from app.extensions import db
from app.movements.models import Movement, MovementType
from app.shared.errors import ConflictError, NotFoundError, ValidationError


def test_create_and_list(ctx) -> None:
    service = CategoryService()
    with capture_logs() as logs:
        created = service.create(CategoryForm(name="  Comida  "))
    assert created.name == "Comida"
    assert [category.name for category in service.list_all()] == ["Comida"]
    assert any(entry["event"] == "category.created" for entry in logs)


def test_create_duplicate_is_case_insensitive(ctx) -> None:
    service = CategoryService()
    service.create(CategoryForm(name="Comida"))
    with pytest.raises(ConflictError):
        service.create(CategoryForm(name="comida"))


@pytest.mark.parametrize("name", ["", "   ", "x" * 81])
def test_create_validation(ctx, name: str) -> None:
    with pytest.raises(ValidationError):
        CategoryService().create(CategoryForm(name=name))


def test_rename_and_duplicate(ctx) -> None:
    service = CategoryService()
    service.create(CategoryForm(name="Comida"))
    other = service.create(CategoryForm(name="Transporte"))

    renamed = service.rename(other.id, CategoryForm(name="Ocio"))
    assert renamed.name == "Ocio"

    with pytest.raises(ConflictError):
        service.rename(other.id, CategoryForm(name="comida"))


def test_get_missing_raises(ctx) -> None:
    with pytest.raises(NotFoundError):
        CategoryService().get(uuid4())


def test_delete_blocked_when_in_use(ctx) -> None:
    category = CategoryService().create(CategoryForm(name="Comida"))
    db.session.add(Budget(category_id=category.id, period=date(2026, 11, 1), amount=Decimal("100.00")))
    db.session.add(
        Movement(
            type=MovementType.EXPENSE,
            amount=Decimal("10.00"),
            occurred_on=date(2026, 11, 2),
            category_id=category.id,
        )
    )
    db.session.commit()

    with pytest.raises(ConflictError) as excinfo:
        CategoryService().delete(category.id)

    assert "1 movimientos" in str(excinfo.value)
    assert "1 budgets" in str(excinfo.value)


def test_delete_without_usage(ctx) -> None:
    category = CategoryService().create(CategoryForm(name="Temporal"))
    CategoryService().delete(category.id)
    assert CategoryService().list_all() == []
