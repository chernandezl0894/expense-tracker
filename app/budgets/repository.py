from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, case, func, select

from app.budgets.models import Budget
from app.categories.models import Category
from app.extensions import db
from app.movements.models import Movement, MovementType
from app.shared.periods import month_range


@dataclass(frozen=True)
class BudgetStatus:
    category_id: UUID
    category_name: str
    spent: Decimal
    budget_id: UUID | None
    amount: Decimal | None
    remaining: Decimal | None
    pct: int | None
    is_virtual: bool
    over_budget: bool


class BudgetRepository:
    def status_for_period(self, period: date) -> list[BudgetStatus]:
        start, end = month_range(period)
        spent_expr = func.coalesce(
            func.sum(case((Movement.type == MovementType.EXPENSE, Movement.amount), else_=0)),
            0,
        )
        rows = db.session.execute(
            select(Budget, Category.name, spent_expr.label("spent"))
            .join(Category, Budget.category_id == Category.id)
            .outerjoin(
                Movement,
                and_(
                    Movement.category_id == Budget.category_id,
                    Movement.type == MovementType.EXPENSE,
                    Movement.occurred_on >= start,
                    Movement.occurred_on < end,
                ),
            )
            .where(Budget.period == start)
            .group_by(Budget.id, Category.name)
        ).all()

        statuses: list[BudgetStatus] = []
        for budget, category_name, spent in rows:
            spent_amount = Decimal(spent)
            remaining = Decimal(budget.amount) - spent_amount
            pct = int((spent_amount / Decimal(budget.amount) * 100).quantize(Decimal("1")))
            statuses.append(
                BudgetStatus(
                    category_id=budget.category_id,
                    category_name=category_name,
                    spent=spent_amount,
                    budget_id=budget.id,
                    amount=Decimal(budget.amount),
                    remaining=remaining,
                    pct=pct,
                    is_virtual=False,
                    over_budget=remaining < 0,
                )
            )

        budgeted = select(Budget.category_id).where(Budget.period == start)
        virtual_rows = db.session.execute(
            select(Category.id, Category.name, func.sum(Movement.amount))
            .join(Movement, Movement.category_id == Category.id)
            .where(
                Movement.type == MovementType.EXPENSE,
                Movement.occurred_on >= start,
                Movement.occurred_on < end,
                ~Category.id.in_(budgeted),
            )
            .group_by(Category.id, Category.name)
        ).all()
        for category_id, category_name, spent in virtual_rows:
            statuses.append(
                BudgetStatus(
                    category_id=category_id,
                    category_name=category_name,
                    spent=Decimal(spent),
                    budget_id=None,
                    amount=None,
                    remaining=None,
                    pct=None,
                    is_virtual=True,
                    over_budget=False,
                )
            )

        return sorted(statuses, key=lambda status: status.category_name.lower())

    def get(self, budget_id: UUID) -> Budget | None:
        return db.session.get(Budget, budget_id)

    def upsert(self, category_id: UUID, period: date, amount: Decimal) -> tuple[Budget, bool]:
        budget = db.session.scalar(select(Budget).where(Budget.category_id == category_id, Budget.period == period))
        if budget is None:
            budget = Budget(category_id=category_id, period=period, amount=amount)
            db.session.add(budget)
            created = True
        else:
            budget.amount = amount
            created = False
        db.session.flush()
        return budget, created

    def update(self, budget: Budget, amount: Decimal) -> Budget:
        budget.amount = amount
        db.session.flush()
        return budget

    def delete(self, budget: Budget) -> None:
        db.session.delete(budget)
        db.session.flush()
