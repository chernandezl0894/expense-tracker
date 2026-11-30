from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo

import pytest

from app.shared.periods import PeriodError, current_month, month_range, parse_month


def test_parse_month() -> None:
    assert parse_month("2026-11") == date(2026, 11, 1)
    assert parse_month(" 2026-01 ") == date(2026, 1, 1)


@pytest.mark.parametrize("raw", [None, "", "2026-1", "2026-13", "1999-12", "2101-01", "abc"])
def test_parse_month_invalid(raw: str | None) -> None:
    with pytest.raises(PeriodError):
        parse_month(raw)


def test_month_range_crosses_year() -> None:
    assert month_range(date(2026, 12, 15)) == (date(2026, 12, 1), date(2027, 1, 1))


def test_month_range_regular() -> None:
    assert month_range(date(2026, 11, 30)) == (date(2026, 11, 1), date(2026, 12, 1))


def test_current_month_is_first_day() -> None:
    value = current_month(ZoneInfo("America/Lima"))
    assert value.day == 1
