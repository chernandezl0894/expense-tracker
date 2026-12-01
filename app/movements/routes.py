from __future__ import annotations

from datetime import date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, current_app, flash, render_template, request
from flask.typing import ResponseReturnValue

from app.deps import services
from app.imports.service import MAX_BYTES, MovementImportService, build_template_csv
from app.movements.models import Movement, MovementType
from app.movements.repository import MovementFilters
from app.movements.service import MovementForm
from app.routes_helpers import error_status, invalid_month_response, redirect_after_success, request_month
from app.shared.errors import DomainError, NotFoundError
from app.shared.http import error_toast, error_with_partial, is_htmx, login_required, toast_response
from app.shared.periods import current_month, parse_month

bp = Blueprint("movements", __name__, url_prefix="/movements")


def _settings_timezone() -> ZoneInfo:
    return ZoneInfo(current_app.config["APP_SETTINGS"].timezone)


def _today() -> date:
    return datetime.now(_settings_timezone()).date()


def _parse_type(raw: str | None) -> MovementType | None:
    if not raw:
        return None
    try:
        return MovementType(raw)
    except ValueError:
        return None


def _parse_category(raw: str | None) -> UUID | None:
    if not raw:
        return None
    try:
        return UUID(raw)
    except (AttributeError, TypeError, ValueError):
        return None


def _view_state() -> tuple[date, MovementType | None, UUID | None]:
    raw_month = request.values.get("view_month") or request.values.get("month")
    if raw_month:
        try:
            month = parse_month(raw_month)
        except ValueError:
            month = current_month(_settings_timezone())
    else:
        month = current_month(_settings_timezone())
    return (
        month,
        _parse_type(request.values.get("view_type") or request.values.get("type")),
        _parse_category(request.values.get("view_category_id") or request.values.get("category_id")),
    )


def _default_form(month: date) -> MovementForm:
    return MovementForm(
        type=MovementType.EXPENSE.value,
        amount="",
        occurred_on=_today().isoformat(),
        category_id="",
        note="",
    )


def _movement_form(movement: Movement) -> MovementForm:
    return MovementForm(
        type=movement.type.value,
        amount=str(movement.amount),
        occurred_on=movement.occurred_on.isoformat(),
        category_id=str(movement.category_id),
        note=movement.note or "",
    )


def _panel_content_html(month: date, type_filter: MovementType | None, category_filter: UUID | None) -> str:
    movements = services().movements.list(MovementFilters(month, type_filter, category_filter))
    return render_template(
        "movements/partials/_panel_content.html",
        movements=movements,
        month=month,
        type_filter=type_filter,
        category_filter=category_filter,
        categories=services().categories.list_all(),
    )


def _panel_html(month: date, type_filter: MovementType | None, category_filter: UUID | None) -> str:
    return render_template(
        "movements/partials/panel.html",
        movements=services().movements.list(MovementFilters(month, type_filter, category_filter)),
        month=month,
        type_filter=type_filter,
        category_filter=category_filter,
        categories=services().categories.list_all(),
    )


def _cards_html(month: date) -> str:
    return render_template("movements/partials/_cards.html", totals=services().dashboard.cards(month))


def _oob_panel(month: date, type_filter: MovementType | None, category_filter: UUID | None) -> str:
    return (
        f'<section id="movements-panel" hx-swap-oob="innerHTML">'
        f"{_panel_content_html(month, type_filter, category_filter)}</section>"
    )


def _oob_cards(month: date) -> str:
    return f'<div id="summary-cards" hx-swap-oob="innerHTML">{_cards_html(month)}</div>'


def _form_html(
    form: MovementForm,
    month: date,
    type_filter: MovementType | None,
    category_filter: UUID | None,
    *,
    mode: str = "create",
    movement: Movement | None = None,
    errors: dict[str, str] | None = None,
    banner: str | None = None,
) -> str:
    return render_template(
        "movements/partials/form.html",
        form=form,
        month=month,
        type_filter=type_filter,
        category_filter=category_filter,
        mode=mode,
        movement=movement,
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
    type_filter = _parse_type(request.args.get("type"))
    category_filter = _parse_category(request.args.get("category_id"))
    return render_template(
        "movements/index.html",
        month=month,
        movements=services().movements.list(MovementFilters(month, type_filter, category_filter)),
        type_filter=type_filter,
        category_filter=category_filter,
        categories=services().categories.list_all(),
        totals=services().dashboard.cards(month),
        form=_default_form(month),
        errors={},
        banner=None,
        mode="create",
        movement=None,
    )


@bp.get("/import")
@login_required
def import_page() -> ResponseReturnValue:
    month = request_month()
    if month is None:
        return invalid_month_response()
    return render_template("movements/import.html", month=month, errors=[])


@bp.get("/import/template")
@login_required
def template_csv() -> ResponseReturnValue:
    content = "\ufeff" + build_template_csv()
    return Response(
        content,
        content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="plantilla-movimientos.csv"'},
    )


@bp.post("/import")
@login_required
def import_csv() -> ResponseReturnValue:
    month, _, _ = _view_state()
    file = request.files.get("file")
    errors: list[str] = []

    if file is None or not file.filename:
        errors = ["Selecciona un archivo CSV."]
    elif not file.filename.lower().endswith(".csv"):
        errors = ["El archivo debe tener extensión .csv."]
    else:
        raw = file.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            errors = ["El archivo supera el límite de 2 MB."]
        else:
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                errors = ["El archivo debe estar codificado en UTF-8."]
            else:
                result = MovementImportService(timezone=current_app.config["APP_SETTINGS"].timezone).import_text(text)
                if result.errors:
                    errors = result.errors
                else:
                    flash(
                        f"Importados {result.created} movimientos. "
                        f"Categorías creadas: {len(result.categories_created)}.",
                        "success",
                    )
                    return redirect_after_success("movements.index", month=month.strftime("%Y-%m"))

    return render_template("movements/import.html", month=month, errors=errors), 422


@bp.get("/new")
@login_required
def new() -> ResponseReturnValue:
    month, type_filter, category_filter = _view_state()
    return _form_html(_default_form(month), month, type_filter, category_filter)


@bp.get("/<uuid:movement_id>/edit")
@login_required
def edit(movement_id: UUID) -> ResponseReturnValue:
    try:
        movement = services().movements.get(movement_id)
    except NotFoundError as exc:
        if is_htmx():
            return error_toast(exc.message, 404)
        raise
    month, type_filter, category_filter = _view_state()
    return _form_html(
        _movement_form(movement),
        month,
        type_filter,
        category_filter,
        mode="edit",
        movement=movement,
    )


def _form_error(
    exc: DomainError,
    form: MovementForm,
    month: date,
    type_filter: MovementType | None,
    category_filter: UUID | None,
    *,
    mode: str,
    movement: Movement | None = None,
) -> ResponseReturnValue:
    if isinstance(exc, NotFoundError) and is_htmx():
        return error_toast(exc.message, 404)

    status = error_status(exc)
    errors = {exc.field: exc.message} if exc.field else {}
    banner = exc.message if not exc.field else None
    if is_htmx():
        return (
            _form_html(
                form,
                month,
                type_filter,
                category_filter,
                mode=mode,
                movement=movement,
                errors=errors,
                banner=banner,
            ),
            status,
            {"X-Error-Fragment": "1"},
        )
    return (
        render_template(
            "movements/index.html",
            month=month,
            movements=services().movements.list(MovementFilters(month, type_filter, category_filter)),
            type_filter=type_filter,
            category_filter=category_filter,
            categories=services().categories.list_all(),
            totals=services().dashboard.cards(month),
            form=form,
            errors=errors,
            banner=banner,
            mode=mode,
            movement=movement,
        ),
        status,
    )


@bp.post("")
@login_required
def create() -> ResponseReturnValue:
    form = MovementForm(
        type=request.form.get("type", ""),
        amount=request.form.get("amount", ""),
        occurred_on=request.form.get("occurred_on", ""),
        category_id=request.form.get("category_id", ""),
        note=request.form.get("note", ""),
    )
    month, type_filter, category_filter = _view_state()
    try:
        services().movements.create(form)
    except DomainError as exc:
        return _form_error(exc, form, month, type_filter, category_filter, mode="create")

    if not is_htmx():
        return redirect_after_success(
            "movements.index",
            month=month.strftime("%Y-%m"),
            type=type_filter.value if type_filter else None,
            category_id=str(category_filter) if category_filter else None,
        )
    html = (
        _form_html(_default_form(month), month, type_filter, category_filter)
        + _oob_panel(month, type_filter, category_filter)
        + _oob_cards(month)
    )
    return toast_response(html, "Movimiento creado")


@bp.put("/<uuid:movement_id>")
@login_required
def update(movement_id: UUID) -> ResponseReturnValue:
    try:
        movement = services().movements.get(movement_id)
    except NotFoundError as exc:
        if is_htmx():
            return error_toast(exc.message, 404)
        raise
    form = MovementForm(
        type=request.form.get("type", ""),
        amount=request.form.get("amount", ""),
        occurred_on=request.form.get("occurred_on", ""),
        category_id=request.form.get("category_id", ""),
        note=request.form.get("note", ""),
    )
    month, type_filter, category_filter = _view_state()
    try:
        services().movements.update(movement_id, form)
    except DomainError as exc:
        return _form_error(
            exc,
            form,
            month,
            type_filter,
            category_filter,
            mode="edit",
            movement=movement,
        )

    if not is_htmx():
        return redirect_after_success(
            "movements.index",
            month=month.strftime("%Y-%m"),
            type=type_filter.value if type_filter else None,
            category_id=str(category_filter) if category_filter else None,
        )
    html = (
        _form_html(_default_form(month), month, type_filter, category_filter)
        + _oob_panel(month, type_filter, category_filter)
        + _oob_cards(month)
    )
    return toast_response(html, "Movimiento actualizado")


@bp.delete("/<uuid:movement_id>")
@login_required
def delete(movement_id: UUID) -> ResponseReturnValue:
    month, type_filter, category_filter = _view_state()
    try:
        services().movements.delete(movement_id)
    except DomainError as exc:
        if is_htmx():
            return error_with_partial(
                _panel_html(month, type_filter, category_filter) + _oob_cards(month),
                exc.message,
                error_status(exc),
            )
        raise

    if not is_htmx():
        return redirect_after_success(
            "movements.index",
            month=month.strftime("%Y-%m"),
            type=type_filter.value if type_filter else None,
            category_id=str(category_filter) if category_filter else None,
        )
    return _panel_html(month, type_filter, category_filter) + _oob_cards(month)
