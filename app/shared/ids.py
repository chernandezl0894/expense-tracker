"""UUIDv7 según RFC 9562, sin dependencias externas."""

from __future__ import annotations

import os
import time
import uuid

_MAX_MS = 1 << 48


def uuid7(ts_ms: int | None = None) -> uuid.UUID:
    """Genera un UUIDv7 con timestamp en milisegundos.

    ``ts_ms`` se puede inyectar en tests para obtener un orden determinista.
    """
    if ts_ms is None:
        ts_ms = time.time_ns() // 1_000_000
    if not 0 <= ts_ms < _MAX_MS:
        raise ValueError("ts_ms fuera del rango de 48 bits")

    rand_a = int.from_bytes(os.urandom(2), "big") & 0x0FFF
    rand_b = int.from_bytes(os.urandom(8), "big") & ((1 << 62) - 1)

    value = ((ts_ms & (_MAX_MS - 1)) << 80) | (0x7 << 76) | (rand_a << 64) | (0b10 << 62) | rand_b
    return uuid.UUID(int=value)
