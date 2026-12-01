from __future__ import annotations

from datetime import date
from uuid import UUID
from zoneinfo import ZoneInfo

from flask import Blueprint, current_app, render_template, request
from flask.typing import ResponseReturnValue

from app.budgets.service import BudgetForm, BudgetUpdateForm
from app.deps import services
from app.routes_helpers import error_status, invalid_month_response, redirect_after_success, request_month
from app.shared.errors import DomainError, NotFoundError
from app.shared.http import error_toast, error_with_partial, is_htmx, login_required, toast_response
from app.shared.periods import current_month, parse_month

bp = Blueprint("budgets", __name__, url_prefix="/budgets")


def _view_month() -> date:
    raw = request.values.get("view_month") or request.values.get("month")
    if raw:
        try:
            return parse_month(raw)
        except ValueError:
            pass
    return current_month(ZoneInfo(current_app.config["APP_SETTINGS"].timezone))


def _rows_html(month: date) -> str:
    return render_template(
        "budgets/partials/_rows.html",
        statuses=services().budgets.list_for_period(month),
        month=month,
    )


def _table_html(month: date) -> str:
    return render_template(
        "budgets/partials/table.html",
        statuses=services().budgets.list_for_period(month),
        month=month,
    )


def _new_form(month: date) -> BudgetForm:
    return BudgetForm(category_id="", period=month.strftime("%Y-%m"), amount="")


def _budget_form(budget) -> BudgetForm:
    return BudgetForm(
        category_id=str(budget.category_id),
        period=budget.period.strftime("%Y-%m"),
        amount=str(budget.amount),
    )


def _form_html(
    form: BudgetForm,
    view_month: date,
    *,
    mode: str = "create",
    budget=None,
    errors: dict[str, str] | None = None,
    banner: str | None = None,
) -> str:
    return render_template(
        "budgets/partials/form.html",
        form=form,
        view_month=view_month,
        mode=mode,
        budget=budget,
        categories=services().categories.list_all(),
        errors=errors or {},
        banner=banner,
    )


@bp.get("")
@login_required
def index() -> ResponseReturnValue:
    month = request_month()
    if month is None:
        return invalid_month_response()
    return render_template(
        "budgets/index.html",
        month=month,
        view_month=month,
        statuses=services().budgets.list_for_period(month),
        form=_new_form(month),
        categories=services().categories.list_all(),
        errors={},
        banner=None,
        mode="create",
        budget=None,
    )


@bp.get("/new")
@login_required
def new() -> ResponseReturnValue:
    month = _view_month()
    return _form_html(_new_form(month), month)


@bp.get("/<uuid:budget_id>/edit")
@login_required
def edit(budget_id: UUID) -> ResponseReturnValue:
    try:
        budget = services().budgets.get(budget_id)
    except NotFoundError as exc:
        if is_htmx():
            return error_toast(exc.message, 404)
        raise
    month = _view_month()
    return _form_html(_budget_form(budget), month, mode="edit", budget=budget)


def _form_error(exc: DomainError, form: BudgetForm, view_month: date, *, mode: str, budget=None) -> ResponseReturnValue:
    if isinstance(exc, NotFoundError) and is_htmx():
        return error_toast(exc.message, 404)
    status = error_status(exc)
    errors = {exc.field: exc.message} if exc.field else {}
    banner = exc.message if not exc.field else None
    if is_htmx():
        return (
            _form_html(form, view_month, mode=mode, budget=budget, errors=errors, banner=banner),
            status,
            {"X-Error-Fragment": "1"},
        )
    return (
        render_template(
            "budgets/index.html",
            month=view_month,
            view_month=view_month,
            statuses=services().budgets.list_for_period(view_month),
            form=form,
            categories=services().categories.list_all(),
            errors=errors,
            banner=banner,
            mode=mode,
            budget=budget,
        ),
        status,
    )


@bp.post("")
@login_required
def create() -> ResponseReturnValue:
    form = BudgetForm(
        category_id=request.form.get("category_id", ""),
        period=request.form.get("period", ""),
        amount=request.form.get("amount", ""),
    )
    month = _view_month()
    try:
        _, created = services().budgets.set(form)
    except DomainError as exc:
        return _form_error(exc, form, month, mode="create")

    if not is_htmx():
        return redirect_after_success("budgets.index", month=month.strftime("%Y-%m"))
    html = _form_html(_new_form(month), month) + (
        f'<section id="budget-table" hx-swap-oob="innerHTML">{_rows_html(month)}</section>'
    )
    return toast_response(html, "Budget creado" if created else "Budget actualizado")


@bp.put("/<uuid:budget_id>")
@login_required
def update(budget_id: UUID) -> ResponseReturnValue:
    month = _view_month()
    try:
        budget = services().budgets.get(budget_id)
    except NotFoundError as exc:
        if is_htmx():
            return error_toast(exc.message, 404)
        raise

    form = BudgetUpdateForm(amount=request.form.get("amount", ""))
    display_form = BudgetForm(
        category_id=str(budget.category_id),
        period=budget.period.strftime("%Y-%m"),
        amount=form.amount,
    )
    try:
        services().budgets.update(budget_id, form)
    except DomainError as exc:
        return _form_error(exc, display_form, month, mode="edit", budget=budget)

    if not is_htmx():
        return redirect_after_success("budgets.index", month=month.strftime("%Y-%m"))
    html = _form_html(_new_form(month), month) + (
        f'<section id="budget-table" hx-swap-oob="innerHTML">{_rows_html(month)}</section>'
    )
    return toast_response(html, "Budget actualizado")


@bp.delete("/<uuid:budget_id>")
@login_required
def delete(budget_id: UUID) -> ResponseReturnValue:
    month = _view_month()
    try:
        services().budgets.delete(budget_id)
    except DomainError as exc:
        if is_htmx():
            return error_with_partial(_table_html(month), exc.message, error_status(exc))
        raise

    if not is_htmx():
        return redirect_after_success("budgets.index", month=month.strftime("%Y-%m"))
    return _table_html(month)
