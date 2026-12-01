from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import structlog
from sqlalchemy.exc import IntegrityError

from app.categories.repository import CategoryRepository
from app.extensions import db
from app.movements.models import MovementType
from app.movements.repository import MovementRepository
from app.shared.money import parse_amount

logger = structlog.get_logger("imports")

MAX_BYTES = 2 * 1024 * 1024
MAX_ROWS = 5000

HEADER_ALIASES = {
    "fecha": "fecha",
    "date": "fecha",
    "tipo": "tipo",
    "type": "tipo",
    "categoria": "categoria",
    "categoría": "categoria",
    "category": "categoria",
    "monto": "monto",
    "amount": "monto",
    "nota": "nota",
    "note": "nota",
}

TYPE_ALIASES = {
    "ingreso": MovementType.INCOME,
    "income": MovementType.INCOME,
    "gasto": MovementType.EXPENSE,
    "expense": MovementType.EXPENSE,
    "deuda": MovementType.TRANSACTION,
    "transaction": MovementType.TRANSACTION,
    "pago": MovementType.TRANSACTION,
    "pago de deuda": MovementType.TRANSACTION,
}

TEMPLATE_ROWS = (
    ("2026-01-15", "gasto", "Alimentación", "45.90", "Supermercado"),
    ("2026-01-16", "ingreso", "Salario", "2500.00", "Quincena"),
    ("2026-01-20", "deuda", "Tarjetas", "300.00", "Pago tarjeta"),
)


@dataclass
class ImportResult:
    created: int = 0
    categories_created: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class _ParsedRow:
    type: MovementType
    amount: Decimal
    occurred_on: date
    category_name: str
    note: str | None


def build_template_csv() -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(("fecha", "tipo", "categoria", "monto", "nota"))
    writer.writerows(TEMPLATE_ROWS)
    return buffer.getvalue()


class MovementImportService:
    def __init__(
        self,
        category_repository: CategoryRepository | None = None,
        movement_repository: MovementRepository | None = None,
        timezone: str = "America/Lima",
    ) -> None:
        self.categories = category_repository or CategoryRepository()
        self.movements = movement_repository or MovementRepository()
        self.timezone = timezone

    def import_text(self, text: str) -> ImportResult:
        reader = csv.DictReader(io.StringIO(text))
        raw_headers = reader.fieldnames or []
        headers = {raw.strip().lower(): raw for raw in raw_headers}
        mapping = {canonical: headers[raw] for raw, canonical in HEADER_ALIASES.items() if raw in headers}

        missing = [name for name in ("fecha", "tipo", "categoria", "monto") if name not in mapping]
        if missing:
            return ImportResult(errors=[f"Faltan columnas obligatorias: {', '.join(missing)}."])

        by_name = {category.name.lower(): category for category in self.categories.list_all()}
        pending_categories: dict[str, str] = {}
        parsed: list[_ParsedRow] = []
        errors: list[str] = []
        today = datetime.now(ZoneInfo(self.timezone)).date()

        for line_number, row in enumerate(reader, start=2):
            values = {canonical: (row.get(original) or "").strip() for canonical, original in mapping.items()}
            if not any(values.values()):
                continue
            if len(parsed) >= MAX_ROWS:
                errors.append(f"El archivo supera el máximo de {MAX_ROWS} filas.")
                break

            row_errors: list[str] = []
            try:
                occurred_on = date.fromisoformat(values["fecha"])
            except ValueError:
                occurred_on = None
                row_errors.append("fecha inválida, usa YYYY-MM-DD")
            if occurred_on is not None and (
                occurred_on < date(2000, 1, 1) or occurred_on > today + timedelta(days=365)
            ):
                row_errors.append("fecha fuera de rango")

            movement_type = TYPE_ALIASES.get(values["tipo"].lower())
            if movement_type is None:
                row_errors.append("tipo inválido (usa ingreso, gasto o deuda)")

            try:
                amount = parse_amount(values["monto"])
            except ValueError as exc:
                amount = None
                row_errors.append(str(exc))

            category_name = values["categoria"]
            if not category_name:
                row_errors.append("la categoría es obligatoria")
            elif len(category_name) > 80:
                row_errors.append("la categoría supera 80 caracteres")

            note = values.get("nota") or None
            if note and len(note) > 500:
                row_errors.append("la nota supera 500 caracteres")

            if row_errors:
                errors.append(f"Fila {line_number}: " + "; ".join(row_errors))
                continue

            assert occurred_on is not None
            assert amount is not None
            assert movement_type is not None
            key = category_name.lower()
            if key not in by_name and key not in pending_categories:
                pending_categories[key] = category_name
            parsed.append(
                _ParsedRow(
                    type=movement_type,
                    amount=amount,
                    occurred_on=occurred_on,
                    category_name=category_name,
                    note=note,
                )
            )

        if errors:
            return ImportResult(errors=errors)
        if not parsed:
            return ImportResult(errors=["El archivo no contiene filas para importar."])

        created_categories: list[str] = []
        try:
            for key, name in pending_categories.items():
                category = self.categories.create(name)
                by_name[key] = category
                created_categories.append(name)
                logger.info("category.created", category_id=str(category.id), source="import")
            for item in parsed:
                self.movements.create(
                    type=item.type,
                    amount=item.amount,
                    occurred_on=item.occurred_on,
                    category_id=by_name[item.category_name.lower()].id,
                    note=item.note,
                )
            db.session.commit()
        except IntegrityError as exc:
            db.session.rollback()
            logger.warning("movements.import_failed", error=str(exc))
            return ImportResult(errors=["No se pudo importar. Revisa las categorías e inténtalo de nuevo."])

        logger.info("movements.imported", count=len(parsed), categories_created=len(created_categories))
        return ImportResult(created=len(parsed), categories_created=created_categories)
