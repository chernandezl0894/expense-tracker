from __future__ import annotations

from dataclasses import dataclass

from flask import current_app

from app.auth.rate_limit import LoginRateLimiter
from app.auth.service import AuthService
from app.budgets.service import BudgetService
from app.categories.service import CategoryService
from app.dashboard.service import DashboardService
from app.movements.service import MovementService


@dataclass(frozen=True)
class Services:
    categories: CategoryService
    budgets: BudgetService
    movements: MovementService
    dashboard: DashboardService
    auth: AuthService


def services() -> Services:
    return current_app.extensions["services"]


def login_limiter() -> LoginRateLimiter:
    return current_app.extensions["login_rate_limiter"]
