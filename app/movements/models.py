from __future__ import annotations

from enum import StrEnum

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Numeric, String, Uuid
from sqlalchemy import Enum as SQLEnum

from app.extensions import db
from app.shared.base import TimestampMixin
from app.shared.ids import uuid7


class MovementType(StrEnum):
    INCOME = "income"
    EXPENSE = "expense"
    TRANSACTION = "transaction"


class Movement(TimestampMixin, db.Model):
    __tablename__ = "movements"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid7)
    type = db.Column(
        SQLEnum(
            MovementType,
            native_enum=False,
            length=16,
            create_constraint=True,
            name="movement_type",
            values_callable=lambda enum: [item.value for item in enum],
        ),
        nullable=False,
    )
    amount = db.Column(Numeric(14, 2), nullable=False)
    occurred_on = db.Column(Date, nullable=False)
    category_id = db.Column(
        Uuid(as_uuid=True),
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=False,
    )
    note = db.Column(String(500), nullable=True)

    category = db.relationship("Category", lazy="selectin")

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_movements_amount_positive"),
        Index("ix_movements_occurred_on", "occurred_on"),
        Index("ix_movements_type_occurred_on", "type", "occurred_on"),
        Index("ix_movements_category_occurred_on", "category_id", "occurred_on"),
    )

    def __repr__(self) -> str:
        return f"<Movement {self.type} {self.amount} {self.occurred_on}>"
