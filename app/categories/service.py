from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

import structlog
from sqlalchemy.exc import IntegrityError

from app.categories.models import Category
from app.categories.repository import CategoryRepository
from app.extensions import db
from app.shared.errors import ConflictError, NotFoundError, ValidationError, translate_integrity_error

logger = structlog.get_logger("categories")


@dataclass(frozen=True)
class CategoryForm:
    name: str


class CategoryService:
    def __init__(self, repository: CategoryRepository | None = None) -> None:
        self.repository = repository or CategoryRepository()

    def list_all(self) -> list[Category]:
        return self.repository.list_all()

    def get(self, category_id: UUID) -> Category:
        category = self.repository.get(category_id)
        if category is None:
            raise NotFoundError("la categoría no existe")
        return category

    def create(self, form: CategoryForm) -> Category:
        name = self._validate_name(form.name)
        if self.repository.get_by_name(name) is not None:
            raise ConflictError("ya existe una categoría con ese nombre")
        try:
            category = self.repository.create(name)
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            error = translate_integrity_error(exc, context="category_create")
            if error is None:
                raise
            raise error from exc
        logger.info("category.created", category_id=str(category.id))
        return category

    def rename(self, category_id: UUID, form: CategoryForm) -> Category:
        name = self._validate_name(form.name)
        category = self.get(category_id)
        other = self.repository.get_by_name(name)
        if other is not None and other.id != category.id:
            raise ConflictError("ya existe una categoría con ese nombre")
        try:
            self.repository.rename(category, name)
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            error = translate_integrity_error(exc, context="category_rename")
            if error is None:
                raise
            raise error from exc
        logger.info("category.renamed", category_id=str(category.id))
        return category

    def delete(self, category_id: UUID) -> None:
        category = self.get(category_id)
        movements, budgets = self.repository.usage(category_id)
        if movements or budgets:
            raise ConflictError(self._usage_message(movements, budgets))
        try:
            self.repository.delete(category)
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            error = translate_integrity_error(exc, context="category_delete")
            if error is None:
                raise
            movements, budgets = self.repository.usage(category_id)
            raise ConflictError(self._usage_message(movements, budgets)) from exc
        logger.info("category.deleted", category_id=str(category_id))

    @staticmethod
    def _validate_name(raw: str) -> str:
        name = raw.strip()
        if not name:
            raise ValidationError("el nombre es obligatorio", field="name")
        if len(name) > 80:
            raise ValidationError("el nombre admite como máximo 80 caracteres", field="name")
        return name

    @staticmethod
    def _usage_message(movements: int, budgets: int) -> str:
        return f"no se puede borrar la categoría: tiene {movements} movimientos y {budgets} budgets"
