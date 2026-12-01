from __future__ import annotations

from flask import render_template
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException

from app.shared.errors import ConflictError, DomainError, ValidationError
from app.shared.http import error_toast, is_htmx


def register_error_handlers(app) -> None:
    @app.errorhandler(CSRFError)
    def handle_csrf(exc):
        message = "La sesión expiró. Recarga la página e intenta de nuevo."
        if is_htmx():
            return error_toast(message, 400)
        return render_template("errors/error.html", code=400, message=message), 400

    @app.errorhandler(DomainError)
    def handle_domain(exc):
        status = 422 if isinstance(exc, ValidationError) else 409 if isinstance(exc, ConflictError) else 404
        if is_htmx():
            return error_toast(exc.message, status)
        return render_template("errors/error.html", code=status, message=exc.message), status

    @app.errorhandler(HTTPException)
    def handle_http(exc):
        if is_htmx():
            return error_toast(exc.description or "Error", exc.code or 500)
        return (
            render_template("errors/error.html", code=exc.code or 500, message=exc.description or "Error"),
            exc.code or 500,
        )

    @app.errorhandler(Exception)
    def handle_unhandled(exc):
        app.logger.exception("unhandled_exception")
        message = "Ocurrió un error inesperado."
        if is_htmx():
            return error_toast(message, 500)
        return render_template("errors/error.html", code=500, message=message), 500
