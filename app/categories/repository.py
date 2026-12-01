from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select

from app.budgets.models import Budget
from app.categories.models import Category
from app.extensions import db
from app.movements.models import Movement


class CategoryRepository:
    def list_all(self) -> list[Category]:
        return list(db.session.scalars(select(Category).order_by(func.lower(Category.name))))

    def get(self, category_id: UUID) -> Category | None:
        return db.session.get(Category, category_id)

    def get_by_name(self, name: str) -> Category | None:
        return db.session.scalar(select(Category).where(func.lower(Category.name) == name.strip().lower()))

    def create(self, name: str) -> Category:
        category = Category(name=name)
        db.session.add(category)
        db.session.flush()
        return category

    def rename(self, category: Category, name: str) -> Category:
        category.name = name
        db.session.flush()
        return category

    def delete(self, category: Category) -> None:
        db.session.delete(category)
        db.session.flush()

    def usage(self, category_id: UUID) -> tuple[int, int]:
        movements = db.session.scalar(
            select(func.count()).select_from(Movement).where(Movement.category_id == category_id)
        )
        budgets = db.session.scalar(select(func.count()).select_from(Budget).where(Budget.category_id == category_id))
        return int(movements or 0), int(budgets or 0)
