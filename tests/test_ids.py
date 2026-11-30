from __future__ import annotations

import uuid

import pytest

from app.shared.ids import uuid7


def test_uuid7_version_and_variant() -> None:
    value = uuid7()
    assert value.version == 7
    assert value.variant == uuid.RFC_4122


def test_uuid7_encodes_timestamp_in_high_bits() -> None:
    ts_ms = 1_700_000_000_000
    value = uuid7(ts_ms=ts_ms)
    assert value.int >> 80 == ts_ms


def test_uuid7_ordering_by_timestamp() -> None:
    assert uuid7(ts_ms=1_000).int < uuid7(ts_ms=2_000).int


@pytest.mark.parametrize("ts_ms", [-1, 1 << 48])
def test_uuid7_rejects_out_of_range(ts_ms: int) -> None:
    with pytest.raises(ValueError):
        uuid7(ts_ms=ts_ms)
