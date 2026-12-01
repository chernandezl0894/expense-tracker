from __future__ import annotations

from app.extensions import db
from app.models import Budget, Category, Movement


def test_models_register_expected_tables() -> None:
    assert {"categories", "budgets", "movements"} <= set(db.metadata.tables)


def test_category_name_index_is_case_insensitive() -> None:
    index_names = {index.name for index in Category.__table__.indexes}
    assert "uq_categories_name_lower" in index_names


def test_budget_constraints_are_registered() -> None:
    constraints = {constraint.name for constraint in Budget.__table__.constraints}
    assert {"ck_budgets_amount_positive", "ck_budgets_period_first_day", "uq_budgets_category_period"} <= constraints


def test_movement_constraints_and_indexes_are_registered() -> None:
    constraints = {constraint.name for constraint in Movement.__table__.constraints}
    indexes = {index.name for index in Movement.__table__.indexes}
    assert "ck_movements_amount_positive" in constraints
    assert "movement_type" in constraints
    assert {"ix_movements_occurred_on", "ix_movements_type_occurred_on"} <= indexes


def test_models_have_readable_repr() -> None:
    assert "Category" in repr(Category(name="Comida"))
    assert "Budget" in repr(Budget(period=None, amount=1))
    assert "Movement" in repr(Movement(type="expense", amount=1, occurred_on=None))
