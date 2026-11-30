from __future__ import annotations

from decimal import Decimal

import pytest

from app.shared.money import AmountError, format_money, parse_amount


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("1234.56", Decimal("1234.56")),
        ("1234,56", Decimal("1234.56")),
        (" 1234.5 ", Decimal("1234.50")),
        ("999999999999.99", Decimal("999999999999.99")),
    ],
)
def test_parse_amount_valid(raw: str, expected: Decimal) -> None:
    assert parse_amount(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "",
        "   ",
        "0",
        "-1",
        "abc",
        "1,234.56",
        "1.234.567",
        "1,234,567",
        "1234.567",
        "1e3",
        "1000000000000.00",
    ],
)
def test_parse_amount_invalid(raw: str | None) -> None:
    with pytest.raises(AmountError):
        parse_amount(raw)


def test_format_money() -> None:
    assert format_money(Decimal("1234.5")) == "S/ 1,234.50"
