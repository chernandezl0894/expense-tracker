"""Parseo y formato de montos en soles peruanos."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation

MAX_AMOUNT = Decimal("999999999999.99")
TWO_PLACES = Decimal("0.01")


class AmountError(ValueError):
    """El monto recibido no es un decimal válido o está fuera de rango."""


def parse_amount(raw: str | None) -> Decimal:
    if raw is None or not raw.strip():
        raise AmountError("el monto es obligatorio")

    value = raw.strip().replace(" ", "")
    if "," in value and "." in value:
        raise AmountError("usa 1234.56")
    if value.count(",") > 1 or value.count(".") > 1:
        raise AmountError("usa 1234.56")
    if "," in value:
        value = value.replace(",", ".")

    integer, _, decimals = value.partition(".")
    if not integer.isdigit() or (decimals and not decimals.isdigit()):
        raise AmountError("el monto debe ser un número")
    if decimals and len(decimals) > 2:
        raise AmountError("el monto admite como máximo 2 decimales")

    try:
        amount = Decimal(value)
    except InvalidOperation as exc:
        raise AmountError("el monto debe ser un número") from exc

    if amount <= 0:
        raise AmountError("el monto debe ser mayor que cero")
    if amount > MAX_AMOUNT:
        raise AmountError("el monto es demasiado grande")

    return amount.quantize(TWO_PLACES)


def format_money(value: Decimal) -> str:
    return f"S/ {value:,.2f}"
