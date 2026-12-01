from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from structlog.testing import capture_logs

from app.categories.service import CategoryForm, CategoryService
from app.movements.models import MovementType
from app.movements.repository import MovementFilters, MovementRepository
from app.movements.service import MovementForm, MovementService
from app.shared.errors import NotFoundError, ValidationError
from app.shared.periods import month_range

NOVEMBER = date(2026, 11, 1)


def _category(name: str = "Comida"):
    return CategoryService().create(CategoryForm(name=name))


def _form(
    category,
    *,
    type: str = "expense",
    amount: str = "10.00",
    occurred_on: str = "2026-11-05",
    note: str = "",
    category_id: str | None = None,
) -> MovementForm:
    return MovementForm(
        type=type,
        amount=amount,
        occurred_on=occurred_on,
        category_id=category_id or str(category.id),
        note=note,
    )


def test_create_and_get(ctx) -> None:
    category = _category()
    with capture_logs() as logs:
        movement = MovementService().create(_form(category))

    assert movement.type == MovementType.EXPENSE
    assert movement.amount == Decimal("10.00")
    assert movement.note is None
    assert any(entry["event"] == "movement.created" for entry in logs)

    fetched = MovementService().get(movement.id)
    assert fetched.id == movement.id


def test_list_filters_and_order(ctx) -> None:
    category = _category("Comida")
    other = _category("Transporte")
    service = MovementService()

    service.create(_form(category, occurred_on="2026-11-05"))
    service.create(_form(category, occurred_on="2026-11-20", type="income"))
    service.create(_form(other, occurred_on="2026-11-10"))
    service.create(_form(category, occurred_on="2026-12-01"))

    movements = service.list(MovementFilters(month=NOVEMBER))
    assert [movement.occurred_on for movement in movements] == [
        date(2026, 11, 20),
        date(2026, 11, 10),
        date(2026, 11, 5),
    ]

    incomes = service.list(MovementFilters(month=NOVEMBER, type=MovementType.INCOME))
    assert len(incomes) == 1

    category_movements = service.list(MovementFilters(month=NOVEMBER, category_id=category.id))
    assert len(category_movements) == 2


def test_totals_exclude_transactions_from_balance(ctx) -> None:
    category = _category()
    service = MovementService()
    service.create(_form(category, type="income", amount="100.00"))
    service.create(_form(category, type="expense", amount="30.00"))
    service.create(_form(category, type="transaction", amount="20.00"))

    start, end = month_range(NOVEMBER)
    totals = MovementRepository().totals(start, end)

    assert totals.income == Decimal("100.00")
    assert totals.expense == Decimal("30.00")
    assert totals.debt_payments == Decimal("20.00")
    assert totals.balance == Decimal("70.00")


def test_update_changes_fields(ctx) -> None:
    category = _category()
    service = MovementService()
    movement = service.create(_form(category))

    updated = service.update(
        movement.id,
        _form(category, type="income", amount="25.00", note="  hola  "),
    )

    assert updated.type == MovementType.INCOME
    assert updated.amount == Decimal("25.00")
    assert updated.note == "hola"


def test_delete(ctx) -> None:
    category = _category()
    service = MovementService()
    movement = service.create(_form(category))

    service.delete(movement.id)

    with pytest.raises(NotFoundError):
        service.get(movement.id)


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"type": "otro"}, "type"),
        ({"amount": "0"}, "amount"),
        ({"occurred_on": "2026-13-01"}, "occurred_on"),
        ({"occurred_on": "2999-01-01"}, "occurred_on"),
        ({"note": "x" * 501}, "note"),
        ({"category_id": "no-es-uuid"}, "category_id"),
    ],
)
def test_form_validation(ctx, overrides: dict, field: str) -> None:
    category = _category()
    with pytest.raises(ValidationError) as excinfo:
        MovementService().create(_form(category, **overrides))
    assert excinfo.value.field == field


def test_missing_category_is_validation_error(ctx) -> None:
    category = _category()
    with pytest.raises(ValidationError) as excinfo:
        MovementService().create(_form(category, category_id=str(uuid4())))
    assert excinfo.value.field == "category_id"


def test_recent_returns_latest_globally(ctx) -> None:
    category = _category()
    service = MovementService()
    for month in range(1, 11):
        service.create(_form(category, occurred_on=f"2026-{month:02d}-01"))

    recent = MovementRepository().recent(8)

    assert len(recent) == 8
    assert recent[0].occurred_on == date(2026, 10, 1)
    assert recent[-1].occurred_on == date(2026, 3, 1)
