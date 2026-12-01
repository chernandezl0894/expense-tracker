from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from structlog.testing import capture_logs

from app.budgets.models import Budget
from app.budgets.service import BudgetForm, BudgetService, BudgetUpdateForm
from app.categories.service import CategoryForm, CategoryService
from app.extensions import db
from app.movements.models import Movement, MovementType
from app.shared.errors import NotFoundError, ValidationError

NOVEMBER = date(2026, 11, 1)


def _category(name: str = "Comida"):
    return CategoryService().create(CategoryForm(name=name))


def _movement(
    category,
    amount: str,
    *,
    occurred_on: date = date(2026, 11, 10),
    movement_type: MovementType = MovementType.EXPENSE,
) -> None:
    db.session.add(
        Movement(
            type=movement_type,
            amount=Decimal(amount),
            occurred_on=occurred_on,
            category_id=category.id,
        )
    )
    db.session.commit()


def _budget(category, amount: str = "100.00", period: str = "2026-11"):
    return BudgetService().set(BudgetForm(category_id=str(category.id), period=period, amount=amount))


def test_set_creates_and_upserts(ctx) -> None:
    category = _category()
    with capture_logs() as logs:
        status, created = _budget(category)

    assert created is True
    assert status.amount == Decimal("100.00")
    assert status.spent == Decimal("0.00")
    assert status.remaining == Decimal("100.00")
    assert any(entry["event"] == "budget.created" for entry in logs)

    updated, created_again = _budget(category, amount="150.00")
    assert created_again is False
    assert updated.amount == Decimal("150.00")
    assert BudgetService().list_for_period(NOVEMBER)[0].amount == Decimal("150.00")


def test_spent_excludes_income_and_transactions(ctx) -> None:
    category = _category()
    _budget(category)
    _movement(category, "10.00")
    _movement(category, "20.00", movement_type=MovementType.INCOME)
    _movement(category, "30.00", movement_type=MovementType.TRANSACTION)

    status = BudgetService().list_for_period(NOVEMBER)[0]

    assert status.spent == Decimal("10.00")
    assert status.remaining == Decimal("90.00")
    assert status.pct == 10
    assert status.over_budget is False


def test_expenses_from_other_month_are_not_counted(ctx) -> None:
    category = _category()
    _budget(category)
    _movement(category, "10.00", occurred_on=date(2026, 12, 2))

    status = BudgetService().list_for_period(NOVEMBER)[0]

    assert status.spent == Decimal("0.00")


def test_over_budget_is_flagged(ctx) -> None:
    category = _category()
    _budget(category, amount="100.00")
    _movement(category, "120.00")

    status = BudgetService().list_for_period(NOVEMBER)[0]

    assert status.remaining == Decimal("-20.00")
    assert status.pct == 120
    assert status.over_budget is True


def test_virtual_row_for_category_without_budget(ctx) -> None:
    category = _category()
    _movement(category, "25.00")

    statuses = BudgetService().list_for_period(NOVEMBER)

    assert len(statuses) == 1
    status = statuses[0]
    assert status.category_id == category.id
    assert status.is_virtual is True
    assert status.budget_id is None
    assert status.amount is None
    assert status.remaining is None
    assert status.pct is None
    assert status.over_budget is False
    assert status.spent == Decimal("25.00")


def test_update_changes_only_amount(ctx) -> None:
    category = _category()
    status, _ = _budget(category, amount="100.00")

    updated = BudgetService().update(status.budget_id, BudgetUpdateForm(amount="130.00"))

    assert updated.amount == Decimal("130.00")
    assert updated.category_id == category.id
    budget = db.session.get(Budget, status.budget_id)
    assert budget is not None
    assert budget.period == NOVEMBER


def test_delete_removes_budget(ctx) -> None:
    category = _category()
    status, _ = _budget(category)

    BudgetService().delete(status.budget_id)

    with pytest.raises(NotFoundError):
        BudgetService().get(status.budget_id)


def test_invalid_category_id_is_validation_error(ctx) -> None:
    with pytest.raises(ValidationError):
        BudgetService().set(BudgetForm(category_id="no-es-uuid", period="2026-11", amount="10.00"))


def test_missing_category_is_validation_error(ctx) -> None:
    with pytest.raises(ValidationError) as excinfo:
        BudgetService().set(BudgetForm(category_id=str(uuid4()), period="2026-11", amount="10.00"))
    assert excinfo.value.field == "category_id"


def test_invalid_period_and_amount(ctx) -> None:
    category = _category()
    with pytest.raises(ValidationError) as period_error:
        BudgetService().set(BudgetForm(category_id=str(category.id), period="2026-13", amount="10.00"))
    assert period_error.value.field == "period"
    with pytest.raises(ValidationError) as amount_error:
        BudgetService().set(BudgetForm(category_id=str(category.id), period="2026-11", amount="0"))
    assert amount_error.value.field == "amount"


def test_update_missing_budget_raises(ctx) -> None:
    with pytest.raises(NotFoundError):
        BudgetService().update(uuid4(), BudgetUpdateForm(amount="10.00"))
