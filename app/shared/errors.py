"""Errores de dominio comunes a todos los módulos."""

from __future__ import annotations

from sqlalchemy.exc import IntegrityError


class DomainError(Exception):
    def __init__(self, message: str, field: str | None = None) -> None:
        self.message = message
        self.field = field
        super().__init__(message)


class ValidationError(DomainError):
    pass


class ConflictError(DomainError):
    pass


class NotFoundError(DomainError):
    pass


def translate_integrity_error(exc: IntegrityError, *, context: str) -> DomainError | None:
    """Traduce un IntegrityError de PostgreSQL a un error de dominio.

    Devuelve ``None`` cuando el SQLSTATE no es conocido; el llamador debe
    relanzar la excepción original en ese caso.
    """
    sqlstate = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)

    if sqlstate == "23503":
        if context == "category_delete":
            return ConflictError("la categoría está en uso")
        return ValidationError("la categoría no existe", field="category_id")
    if sqlstate == "23505":
        if context.startswith("category"):
            return ConflictError("ya existe una categoría con ese nombre")
        if context == "budget":
            return ConflictError("ya existe un budget para esa categoría y mes")
        return ConflictError("ya existe un registro con esos datos")
    if sqlstate == "22P02":
        return ValidationError("identificador inválido", field="category_id")
    return None
