from __future__ import annotations

from sqlalchemy import CheckConstraint, Date, ForeignKey, Index, Numeric, UniqueConstraint, Uuid

from app.extensions import db
from app.shared.base import TimestampMixin
from app.shared.ids import uuid7


class Budget(TimestampMixin, db.Model):
    __tablename__ = "budgets"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid7)
    category_id = db.Column(
        Uuid(as_uuid=True),
        ForeignKey("categories.id", ondelete="RESTRICT"),
        nullable=False,
    )
    period = db.Column(Date, nullable=False)
    amount = db.Column(Numeric(14, 2), nullable=False)

    category = db.relationship("Category", lazy="selectin")

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_budgets_amount_positive"),
        CheckConstraint("EXTRACT(DAY FROM period) = 1", name="ck_budgets_period_first_day"),
        UniqueConstraint("category_id", "period", name="uq_budgets_category_period"),
        Index("ix_budgets_period", "period"),
    )

    def __repr__(self) -> str:
        return f"<Budget {self.category_id} {self.period} {self.amount}>"
