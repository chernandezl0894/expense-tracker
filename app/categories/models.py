from __future__ import annotations

from sqlalchemy import Index, String, Uuid, func

from app.extensions import db
from app.shared.base import TimestampMixin
from app.shared.ids import uuid7


class Category(TimestampMixin, db.Model):
    __tablename__ = "categories"

    id = db.Column(Uuid(as_uuid=True), primary_key=True, default=uuid7)
    name = db.Column(String(80), nullable=False)

    def __repr__(self) -> str:
        return f"<Category {self.name!r}>"


Index("uq_categories_name_lower", func.lower(Category.name), unique=True)
