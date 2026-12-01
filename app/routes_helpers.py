from __future__ import annotations

from datetime import date
from zoneinfo import ZoneInfo

from flask import Response, abort, current_app, redirect, request, url_for

from app.shared.errors import ConflictError, DomainError, ValidationError
from app.shared.http import is_htmx
from app.shared.periods import current_month, parse_month


def request_month() -> date | None:
    raw = request.args.get("month")
    settings = current_app.config["APP_SETTINGS"]
    if not raw:
        return current_month(ZoneInfo(settings.timezone))
    try:
        return parse_month(raw)
    except ValueError:
        return None


def invalid_month_response() -> Response:
    settings = current_app.config["APP_SETTINGS"]
    month = current_month(ZoneInfo(settings.timezone))
    if is_htmx():
        response = Response(status=200)
        response.headers["HX-Redirect"] = f"{request.path}?month={month:%Y-%m}"
        return response
    abort(400)


def redirect_after_success(endpoint: str, **params) -> Response:
    return redirect(url_for(endpoint, **params), code=303)


def error_status(exc: DomainError) -> int:
    if isinstance(exc, ValidationError):
        return 422
    if isinstance(exc, ConflictError):
        return 409
    return 404
