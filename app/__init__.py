from __future__ import annotations

from datetime import timedelta

from flask import Flask, jsonify
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.middleware.proxy_fix import ProxyFix

import app.models  # noqa: F401  (registra todos los mappers)
from app.auth.rate_limit import LoginRateLimiter
from app.auth.routes import bp as auth_bp
from app.auth.service import AuthService
from app.budgets.routes import bp as budgets_bp
from app.budgets.service import BudgetService
from app.categories.routes import bp as categories_bp
from app.categories.service import CategoryService
from app.cli import register_cli
from app.config import Settings
from app.dashboard.routes import bp as dashboard_bp
from app.dashboard.service import DashboardService
from app.deps import Services
from app.errors import register_error_handlers
from app.extensions import csrf, db
from app.logging import configure_logging, register_request_logging
from app.movements.routes import bp as movements_bp
from app.movements.service import MovementService
from app.templating import register_template_helpers


def create_app(settings: Settings | None = None) -> Flask:
    settings = settings or Settings.from_env()
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=settings.secret_key,
        SQLALCHEMY_DATABASE_URI=settings.database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=settings.session_cookie_secure,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=14),
        APP_SETTINGS=settings,
    )

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)
    configure_logging(settings.log_level)
    register_request_logging(app)
    db.init_app(app)
    csrf.init_app(app)

    limiter = LoginRateLimiter()
    app.extensions["login_rate_limiter"] = limiter
    app.extensions["services"] = Services(
        categories=CategoryService(),
        budgets=BudgetService(),
        movements=MovementService(timezone=settings.timezone),
        dashboard=DashboardService(),
        auth=AuthService(settings.app_username, settings.app_password_hash),
    )

    for blueprint in (auth_bp, dashboard_bp, categories_bp, budgets_bp, movements_bp):
        app.register_blueprint(blueprint)

    register_error_handlers(app)
    register_template_helpers(app)
    register_cli(app)

    @app.get("/healthz")
    def healthz():
        try:
            db.session.execute(text("SELECT 1"))
        except SQLAlchemyError:
            db.session.rollback()
            return jsonify({"status": "error", "db": "error"}), 503
        return jsonify({"status": "ok", "db": "ok"})

    return app
