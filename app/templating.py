from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.movements.models import MovementType
from app.shared.money import format_money

MONTHS = (
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
)

TYPE_LABELS = {
    MovementType.INCOME: "Ingreso",
    MovementType.EXPENSE: "Gasto",
    MovementType.TRANSACTION: "Deuda",
}


def money(value: Decimal | None) -> str:
    if value is None:
        return "—"
    return format_money(value)


def month_label(value: date) -> str:
    return f"{MONTHS[value.month - 1]} {value.year}"


def date_label(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def type_label(value: MovementType | str) -> str:
    if isinstance(value, str):
        value = MovementType(value)
    return TYPE_LABELS[value]


def register_template_helpers(app) -> None:
    app.jinja_env.filters["money"] = money
    app.jinja_env.filters["month_label"] = month_label
    app.jinja_env.filters["date_label"] = date_label
    app.jinja_env.filters["type_label"] = type_label
