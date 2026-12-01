from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from uuid import UUID

import structlog
from sqlalchemy.exc import IntegrityError

from app.budgets.models import Budget
from app.budgets.repository import BudgetRepository, BudgetStatus
from app.extensions import db
from app.shared.errors import NotFoundError, ValidationError, translate_integrity_error
from app.shared.money import parse_amount
from app.shared.periods import parse_month

logger = structlog.get_logger("budgets")


@dataclass(frozen=True)
class BudgetForm:
    category_id: str
    period: str
    amount: str


@dataclass(frozen=True)
class BudgetUpdateForm:
    amount: str


class BudgetService:
    def __init__(self, repository: BudgetRepository | None = None) -> None:
        self.repository = repository or BudgetRepository()

    def list_for_period(self, month: date) -> list[BudgetStatus]:
        return self.repository.status_for_period(month.replace(day=1))

    def get(self, budget_id: UUID) -> Budget:
        budget = self.repository.get(budget_id)
        if budget is None:
            raise NotFoundError("el budget no existe")
        return budget

    def set(self, form: BudgetForm) -> tuple[BudgetStatus, bool]:
        category_id = self._parse_category_id(form.category_id)
        try:
            period = parse_month(form.period)
        except ValueError as exc:
            raise ValidationError(str(exc), field="period") from exc
        try:
            amount = parse_amount(form.amount)
        except ValueError as exc:
            raise ValidationError(str(exc), field="amount") from exc
        try:
            budget, created = self.repository.upsert(category_id, period, amount)
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            error = translate_integrity_error(exc, context="budget")
            if error is None:
                raise
            raise error from exc
        logger.info(
            "budget.created" if created else "budget.updated",
            budget_id=str(budget.id),
            period=period.isoformat(),
        )
        return self._status_for_budget(period, budget.id), created

    def update(self, budget_id: UUID, form: BudgetUpdateForm) -> BudgetStatus:
        budget = self.get(budget_id)
        try:
            amount = parse_amount(form.amount)
        except ValueError as exc:
            raise ValidationError(str(exc), field="amount") from exc
        try:
            self.repository.update(budget, amount)
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            error = translate_integrity_error(exc, context="budget")
            if error is None:
                raise
            raise error from exc
        logger.info("budget.updated", budget_id=str(budget.id), period=budget.period.isoformat())
        return self._status_for_budget(budget.period, budget.id)

    def delete(self, budget_id: UUID) -> None:
        budget = self.get(budget_id)
        period = budget.period
        self.repository.delete(budget)
        db.session.commit()
        logger.info("budget.deleted", budget_id=str(budget_id), period=period.isoformat())

    @staticmethod
    def _parse_category_id(raw: str) -> UUID:
        try:
            return UUID(raw)
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValidationError("identificador inválido", field="category_id") from exc

    def _status_for_budget(self, period: date, budget_id: UUID) -> BudgetStatus:
        for status in self.repository.status_for_period(period):
            if status.budget_id == budget_id:
                return status
        raise NotFoundError("el budget no existe")
