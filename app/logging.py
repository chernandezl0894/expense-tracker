from __future__ import annotations

import logging
import sys
import time
import uuid
from typing import Any

import structlog
from flask import Flask, g, request

_JSON_HANDLER_MARKER = "_expense_tracker_json_handler"


def _shared_processors() -> list[Any]:
    return [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
    ]


def configure_logging(level: str = "INFO") -> None:
    """Configura structlog y los loggers de Flask/Gunicorn para emitir JSON."""
    structlog.configure(
        processors=[*_shared_processors(), structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=_shared_processors(),
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.JSONRenderer(),
        ],
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    setattr(handler, _JSON_HANDLER_MARKER, True)

    root = logging.getLogger()
    if not any(getattr(existing, _JSON_HANDLER_MARKER, False) for existing in root.handlers):
        root.addHandler(handler)
    root.setLevel(level.upper())

    for name in ("werkzeug", "gunicorn.error", "gunicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers = [handler]
        logger.propagate = False


def register_request_logging(app: Flask) -> None:
    """Genera/propaga X-Request-ID y emite un log JSON por request."""

    @app.before_request
    def _bind_request_context() -> None:
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        g.request_id = request_id
        g.request_started_at = time.perf_counter()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            http_method=request.method,
            http_path=request.path,
        )

    @app.after_request
    def _log_request(response: Any) -> Any:
        started = getattr(g, "request_started_at", None)
        duration_ms = round((time.perf_counter() - started) * 1000, 2) if started else None
        logger = structlog.get_logger("http")
        log = logger.error if response.status_code >= 500 else logger.info
        log("http.request", status=response.status_code, duration_ms=duration_ms)

        request_id = getattr(g, "request_id", None)
        if request_id:
            response.headers["X-Request-ID"] = request_id
        structlog.contextvars.clear_contextvars()
        return response
