"""Manejo de meses como fechas del primer día y rangos semiabiertos."""

from __future__ import annotations

import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

_MONTH_RE = re.compile(r"^(\d{4})-(\d{2})$")
_MIN_YEAR = 2000
_MAX_YEAR = 2100


class PeriodError(ValueError):
    """El mes recibido no tiene el formato YYYY-MM o está fuera de rango."""


def parse_month(raw: str | None) -> date:
    if raw is None:
        raise PeriodError("el mes es obligatorio")
    match = _MONTH_RE.match(raw.strip())
    if not match:
        raise PeriodError("mes inválido, usa YYYY-MM")

    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise PeriodError("mes inválido, usa YYYY-MM")
    if not _MIN_YEAR <= year <= _MAX_YEAR:
        raise PeriodError("año fuera de rango")
    return date(year, month, 1)


def month_range(day: date) -> tuple[date, date]:
    start = day.replace(day=1)
    end = date(start.year + 1, 1, 1) if start.month == 12 else date(start.year, start.month + 1, 1)
    return start, end


def current_month(tz: ZoneInfo) -> date:
    return datetime.now(tz).date().replace(day=1)
