from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.movements.models import Movement, MovementType
from app.movements.repository import MovementFilters, MovementRepository
from app.shared.errors import NotFoundError, ValidationError, translate_integrity_error
from app.shared.money import parse_amount

logger = structlog.get_logger("movements")


@dataclass(frozen=True)
class MovementForm:
    type: str
    amount: str
    occurred_on: str
    category_id: str
    note: str = ""


class MovementService:
    def __init__(self, repository: MovementRepository | None = None, timezone: str = "America/Lima") -> None:
        self.repository = repository or MovementRepository()
        self.timezone = timezone

    def list(self, filters: MovementFilters) -> list[Movement]:
        return self.repository.list(filters)

    def get(self, movement_id: UUID) -> Movement:
        movement = self.repository.get(movement_id)
        if movement is None:
            raise NotFoundError("el movimiento no existe")
        return movement

    def create(self, form: MovementForm) -> Movement:
        values = self._parse_form(form)
        try:
            movement = self.repository.create(**values)
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            error = translate_integrity_error(exc, context="movement")
            if error is None:
                raise
            raise error from exc
        logger.info("movement.created", movement_id=str(movement.id), type=movement.type.value)
        return movement

    def update(self, movement_id: UUID, form: MovementForm) -> Movement:
        movement = self.get(movement_id)
        values = self._parse_form(form)
        try:
            self.repository.update(movement, **values)
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            error = translate_integrity_error(exc, context="movement")
            if error is None:
                raise
            raise error from exc
        logger.info("movement.updated", movement_id=str(movement.id), type=movement.type.value)
        return movement

    def delete(self, movement_id: UUID) -> None:
        movement = self.get(movement_id)
        movement_type = movement.type
        self.repository.delete(movement)
        db.session.commit()
        logger.info("movement.deleted", movement_id=str(movement_id), type=movement_type.value)

    def _parse_form(self, form: MovementForm) -> dict[str, Any]:
        try:
            movement_type = MovementType(form.type)
        except (TypeError, ValueError) as exc:
            raise ValidationError("tipo inválido", field="type") from exc

        try:
            amount = parse_amount(form.amount)
        except ValueError as exc:
            raise ValidationError(str(exc), field="amount") from exc

        try:
            occurred_on = date.fromisoformat(form.occurred_on.strip())
        except (AttributeError, ValueError) as exc:
            raise ValidationError("fecha inválida, usa YYYY-MM-DD", field="occurred_on") from exc

        today = datetime.now(ZoneInfo(self.timezone)).date()
        if occurred_on < date(2000, 1, 1) or occurred_on > today + timedelta(days=365):
            raise ValidationError("fecha fuera de rango", field="occurred_on")

        try:
            category_id = UUID(form.category_id)
        except (AttributeError, TypeError, ValueError) as exc:
            raise ValidationError("identificador inválido", field="category_id") from exc

        note = (form.note or "").strip()
        if len(note) > 500:
            raise ValidationError("la nota admite como máximo 500 caracteres", field="note")

        return {
            "type": movement_type,
            "amount": amount,
            "occurred_on": occurred_on,
            "category_id": category_id,
            "note": note or None,
        }
