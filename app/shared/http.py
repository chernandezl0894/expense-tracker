"""Helpers HTTP compartidos: HTMX, sesión y respuestas de toast/error."""

from __future__ import annotations

import json
from collections.abc import Callable
from functools import wraps
from html import escape
from typing import Any

from flask import Response, redirect, request, session, url_for


def is_htmx() -> bool:
    return request.headers.get("HX-Request", "").lower() == "true"


def login_required(view: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        if not session.get("authenticated"):
            if is_htmx():
                response = Response(status=200)
                response.headers["HX-Redirect"] = url_for("auth.login")
                return response
            return redirect(url_for("auth.login"))
        return view(*args, **kwargs)

    return wrapped


def toast_response(
    html: str,
    message: str,
    level: str = "success",
    status: int = 200,
    *,
    close_dialog: bool = False,
) -> Response:
    response = Response(html, status=status, mimetype="text/html")
    payload: dict[str, object] = {"toast": {"message": message, "level": level}}
    if close_dialog:
        payload["closeDialog"] = True
    response.headers["HX-Trigger"] = json.dumps(payload)
    return response


def error_toast(message: str, status: int) -> Response:
    """Errores sin parcial principal: el toast reemplaza #toast-root."""
    response = Response(_toast(message, "error"), status=status, mimetype="text/html")
    response.headers["HX-Retarget"] = "#toast-root"
    response.headers["HX-Reswap"] = "innerHTML"
    response.headers["X-Error-Fragment"] = "1"
    return response


def error_with_partial(main_html: str, message: str, status: int) -> Response:
    """Errores con parcial principal (409/404) más un toast OOB."""
    body = f'{main_html}<div id="toast-root" hx-swap-oob="innerHTML">{_toast(message, "error")}</div>'
    response = Response(body, status=status, mimetype="text/html")
    response.headers["X-Error-Fragment"] = "1"
    return response


def _toast(message: str, level: str) -> str:
    return f'<div class="toast toast--{escape(level)}" role="status">{escape(message)}</div>'
