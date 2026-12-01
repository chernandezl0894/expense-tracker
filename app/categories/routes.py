from __future__ import annotations

from uuid import UUID

from flask import Blueprint, render_template, request
from flask.typing import ResponseReturnValue

from app.categories.service import CategoryForm
from app.deps import services
from app.routes_helpers import error_status, redirect_after_success
from app.shared.errors import DomainError, NotFoundError
from app.shared.http import error_toast, error_with_partial, is_htmx, login_required, toast_response

bp = Blueprint("categories", __name__, url_prefix="/categories")


def _rows_html() -> str:
    return render_template("categories/partials/_rows.html", categories=services().categories.list_all())


def _list_html() -> str:
    return render_template("categories/partials/list.html", categories=services().categories.list_all())


def _form_html(
    form: CategoryForm,
    *,
    mode: str = "create",
    category_id: UUID | None = None,
    errors: dict[str, str] | None = None,
    banner: str | None = None,
) -> str:
    return render_template(
        "categories/partials/form.html",
        form=form,
        mode=mode,
        category_id=category_id,
        errors=errors or {},
        banner=banner,
    )


@bp.get("")
@login_required
def index() -> ResponseReturnValue:
    return render_template(
        "categories/index.html",
        categories=services().categories.list_all(),
        form=CategoryForm(name=""),
        errors={},
        banner=None,
        mode="create",
        category_id=None,
    )


@bp.get("/new")
@login_required
def new() -> ResponseReturnValue:
    return _form_html(CategoryForm(name=""))


@bp.get("/<uuid:category_id>/edit")
@login_required
def edit(category_id: UUID) -> ResponseReturnValue:
    try:
        category = services().categories.get(category_id)
    except NotFoundError as exc:
        if is_htmx():
            return error_toast(exc.message, 404)
        raise
    return _form_html(CategoryForm(name=category.name), mode="edit", category_id=category_id)


def _form_error(exc: DomainError, form: CategoryForm, *, mode: str, category_id: UUID | None) -> ResponseReturnValue:
    if isinstance(exc, NotFoundError) and is_htmx():
        return error_toast(exc.message, 404)

    status = error_status(exc)
    errors = {exc.field: exc.message} if exc.field else {}
    banner = exc.message if not exc.field else None
    if is_htmx():
        return (
            _form_html(form, mode=mode, category_id=category_id, errors=errors, banner=banner),
            status,
            {"X-Error-Fragment": "1"},
        )
    return (
        render_template(
            "categories/index.html",
            categories=services().categories.list_all(),
            form=form,
            errors=errors,
            banner=banner,
            mode=mode,
            category_id=category_id,
        ),
        status,
    )


@bp.post("")
@login_required
def create() -> ResponseReturnValue:
    form = CategoryForm(name=request.form.get("name", ""))
    try:
        services().categories.create(form)
    except DomainError as exc:
        return _form_error(exc, form, mode="create", category_id=None)

    if not is_htmx():
        return redirect_after_success("categories.index")
    html = _form_html(CategoryForm(name="")) + f'<div id="category-list" hx-swap-oob="innerHTML">{_rows_html()}</div>'
    return toast_response(html, "Categoría creada")


@bp.put("/<uuid:category_id>")
@login_required
def rename(category_id: UUID) -> ResponseReturnValue:
    form = CategoryForm(name=request.form.get("name", ""))
    try:
        services().categories.rename(category_id, form)
    except DomainError as exc:
        return _form_error(exc, form, mode="edit", category_id=category_id)

    if not is_htmx():
        return redirect_after_success("categories.index")
    html = _form_html(CategoryForm(name="")) + f'<div id="category-list" hx-swap-oob="innerHTML">{_rows_html()}</div>'
    return toast_response(html, "Categoría actualizada")


@bp.delete("/<uuid:category_id>")
@login_required
def delete(category_id: UUID) -> ResponseReturnValue:
    try:
        services().categories.delete(category_id)
    except DomainError as exc:
        if is_htmx():
            return error_with_partial(_list_html(), exc.message, error_status(exc))
        raise

    if not is_htmx():
        return redirect_after_success("categories.index")
    return _list_html()
