from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select

from app.extensions import db
from app.movements.models import Movement, MovementType
from app.shared.periods import month_range


@dataclass(frozen=True)
class MovementFilters:
    month: date
    type: MovementType | None = None
    category_id: UUID | None = None


@dataclass(frozen=True)
class Totals:
    income: Decimal
    expense: Decimal
    debt_payments: Decimal

    @property
    def balance(self) -> Decimal:
        return self.income - self.expense


class MovementRepository:
    def list(self, filters: MovementFilters, limit: int = 200) -> list[Movement]:
        start, end = month_range(filters.month)
        statement = select(Movement).where(Movement.occurred_on >= start, Movement.occurred_on < end)
        if filters.type is not None:
            statement = statement.where(Movement.type == filters.type)
        if filters.category_id is not None:
            statement = statement.where(Movement.category_id == filters.category_id)
        statement = statement.order_by(Movement.occurred_on.desc(), Movement.created_at.desc()).limit(limit)
        return list(db.session.scalars(statement))

    def get(self, movement_id: UUID) -> Movement | None:
        return db.session.get(Movement, movement_id)

    def create(
        self,
        *,
        type: MovementType,
        amount: Decimal,
        occurred_on: date,
        category_id: UUID,
        note: str | None,
    ) -> Movement:
        movement = Movement(
            type=type,
            amount=amount,
            occurred_on=occurred_on,
            category_id=category_id,
            note=note,
        )
        db.session.add(movement)
        db.session.flush()
        return movement

    def update(
        self,
        movement: Movement,
        *,
        type: MovementType,
        amount: Decimal,
        occurred_on: date,
        category_id: UUID,
        note: str | None,
    ) -> Movement:
        movement.type = type
        movement.amount = amount
        movement.occurred_on = occurred_on
        movement.category_id = category_id
        movement.note = note
        db.session.flush()
        return movement

    def delete(self, movement: Movement) -> None:
        db.session.delete(movement)
        db.session.flush()

    def totals(self, start: date, end: date) -> Totals:
        rows = db.session.execute(
            select(Movement.type, func.coalesce(func.sum(Movement.amount), 0))
            .where(Movement.occurred_on >= start, Movement.occurred_on < end)
            .group_by(Movement.type)
        ).all()
        amounts = {MovementType(movement_type): Decimal(total) for movement_type, total in rows}
        return Totals(
            income=amounts.get(MovementType.INCOME, Decimal("0.00")),
            expense=amounts.get(MovementType.EXPENSE, Decimal("0.00")),
            debt_payments=amounts.get(MovementType.TRANSACTION, Decimal("0.00")),
        )

    def recent(self, limit: int = 8) -> list[Movement]:
        statement = select(Movement).order_by(Movement.occurred_on.desc(), Movement.created_at.desc()).limit(limit)
        return list(db.session.scalars(statement))
