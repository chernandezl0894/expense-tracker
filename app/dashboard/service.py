from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.budgets.repository import BudgetRepository, BudgetStatus
from app.movements.models import Movement
from app.movements.repository import MovementRepository, Totals
from app.shared.periods import month_range


@dataclass(frozen=True)
class MonthSummary:
    income: Decimal
    expense: Decimal
    balance: Decimal
    debt_payments: Decimal
    budgets: list[BudgetStatus]
    recent: list[Movement]


class DashboardService:
    def __init__(
        self,
        movement_repository: MovementRepository | None = None,
        budget_repository: BudgetRepository | None = None,
    ) -> None:
        self.movements = movement_repository or MovementRepository()
        self.budgets = budget_repository or BudgetRepository()

    def cards(self, month: date) -> Totals:
        start, end = month_range(month)
        return self.movements.totals(start, end)

    def summary(self, month: date) -> MonthSummary:
        start, _ = month_range(month)
        totals = self.cards(month)
        return MonthSummary(
            income=totals.income,
            expense=totals.expense,
            balance=totals.balance,
            debt_payments=totals.debt_payments,
            budgets=self.budgets.status_for_period(start),
            recent=self.movements.recent(8),
        )
