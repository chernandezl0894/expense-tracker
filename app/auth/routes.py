from __future__ import annotations

import structlog
from flask import Blueprint, make_response, redirect, render_template, request, session, url_for

from app.deps import login_limiter, services
from app.shared.http import login_required

bp = Blueprint("auth", __name__)
logger = structlog.get_logger("auth")


@bp.get("/login")
def login_form():
    if session.get("authenticated"):
        return redirect(url_for("dashboard.index"))
    return render_template("auth/login.html", error=None, username="")


@bp.post("/login")
def login():
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    limiter = login_limiter()
    ip = request.remote_addr or "unknown"

    if not limiter.allow(ip):
        logger.warning("auth.rate_limited", ip=ip)
        response = make_response(
            render_template(
                "auth/login.html",
                error="Demasiados intentos fallidos. Espera unos minutos.",
                username=username,
            ),
            429,
        )
        response.headers["Retry-After"] = str(limiter.retry_after(ip))
        return response

    if not services().auth.authenticate(username, password):
        limiter.record_failure(ip)
        logger.info("auth.login_failed", username=username, ip=ip)
        return (
            render_template(
                "auth/login.html",
                error="Usuario o contraseña incorrectos.",
                username=username,
            ),
            422,
        )

    limiter.reset(ip)
    session.clear()
    session["authenticated"] = True
    session.permanent = True
    logger.info("auth.login_succeeded", username=username, ip=ip)
    return redirect(url_for("dashboard.index"), code=303)


@bp.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("auth.login"), code=303)
