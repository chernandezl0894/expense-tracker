from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.budgets.service import BudgetForm, BudgetService
from app.categories.service import CategoryForm, CategoryService
from app.dashboard.service import DashboardService
from app.movements.service import MovementForm, MovementService

NOVEMBER = date(2026, 11, 1)


def _movement(category, movement_type: str, amount: str, occurred_on: str) -> None:
    MovementService().create(
        MovementForm(
            type=movement_type,
            amount=amount,
            occurred_on=occurred_on,
            category_id=str(category.id),
            note="",
        )
    )


def test_summary_with_budget_and_all_types(ctx) -> None:
    category = CategoryService().create(CategoryForm(name="Comida"))
    BudgetService().set(BudgetForm(category_id=str(category.id), period="2026-11", amount="100.00"))
    _movement(category, "income", "500.00", "2026-11-01")
    _movement(category, "expense", "40.00", "2026-11-05")
    _movement(category, "transaction", "200.00", "2026-11-06")

    summary = DashboardService().summary(NOVEMBER)

    assert summary.income == Decimal("500.00")
    assert summary.expense == Decimal("40.00")
    assert summary.balance == Decimal("460.00")
    assert summary.debt_payments == Decimal("200.00")
    assert len(summary.budgets) == 1
    assert summary.budgets[0].spent == Decimal("40.00")
    assert summary.budgets[0].remaining == Decimal("60.00")
    assert len(summary.recent) == 3


def test_cards_only_returns_totals(ctx) -> None:
    category = CategoryService().create(CategoryForm(name="Comida"))
    _movement(category, "income", "120.00", "2026-11-01")
    _movement(category, "expense", "20.00", "2026-11-02")
    _movement(category, "transaction", "50.00", "2026-11-03")

    cards = DashboardService().cards(NOVEMBER)

    assert cards.income == Decimal("120.00")
    assert cards.expense == Decimal("20.00")
    assert cards.debt_payments == Decimal("50.00")
    assert cards.balance == Decimal("100.00")


def test_summary_includes_virtual_budget_rows(ctx) -> None:
    category = CategoryService().create(CategoryForm(name="Comida"))
    _movement(category, "expense", "25.00", "2026-11-04")

    summary = DashboardService().summary(NOVEMBER)

    assert len(summary.budgets) == 1
    assert summary.budgets[0].is_virtual is True
    assert summary.budgets[0].spent == Decimal("25.00")


def test_summary_is_month_scoped_but_recent_is_global(ctx) -> None:
    category = CategoryService().create(CategoryForm(name="Comida"))
    _movement(category, "expense", "25.00", "2026-10-31")
    _movement(category, "expense", "10.00", "2026-11-04")
    _movement(category, "expense", "5.00", "2026-12-01")

    summary = DashboardService().summary(NOVEMBER)

    assert summary.expense == Decimal("10.00")
    assert len(summary.recent) == 3
