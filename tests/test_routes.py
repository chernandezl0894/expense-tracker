from __future__ import annotations

import json
from zoneinfo import ZoneInfo

from app import create_app
from app.categories.models import Category
from app.extensions import db
from app.shared.periods import current_month


def _login(client):
    return client.post("/login", data={"username": "test", "password": "test"})


def _htmx(headers: dict | None = None) -> dict:
    base = {"HX-Request": "true"}
    if headers:
        base.update(headers)
    return base


def _category_id(app) -> str:
    with app.app_context():
        category = db.session.query(Category).order_by(Category.created_at).first()
        assert category is not None
        return str(category.id)


def test_login_page_and_private_redirect(client) -> None:
    page = client.get("/login")
    assert page.status_code == 200
    assert "Entrar" in page.get_data(as_text=True)

    response = client.get("/")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_login_success_and_dashboard(client) -> None:
    response = _login(client)
    assert response.status_code == 303
    assert response.headers["Location"].endswith("/")

    dashboard = client.get("/")
    assert dashboard.status_code == 200
    body = dashboard.get_data(as_text=True)
    assert "Resumen" in body
    assert 'id="toast-root"' in body
    assert 'id="summary-cards"' in body


def test_login_failure(client) -> None:
    response = client.post("/login", data={"username": "test", "password": "mala"})
    assert response.status_code == 422
    assert "incorrectos" in response.get_data(as_text=True)


def test_login_rate_limit(client) -> None:
    for _ in range(5):
        assert client.post("/login", data={"username": "test", "password": "mala"}).status_code == 422

    blocked = client.post("/login", data={"username": "test", "password": "mala"})
    assert blocked.status_code == 429
    assert "Retry-After" in blocked.headers


def test_logout(client) -> None:
    _login(client)
    response = client.post("/logout")
    assert response.status_code == 303
    assert client.get("/").status_code == 302


def test_pages_use_dialog_for_forms(client) -> None:
    _login(client)
    for path, label in (
        ("/movements", "Nuevo movimiento"),
        ("/budgets", "Nuevo presupuesto"),
        ("/categories", "Nueva categoría"),
    ):
        body = client.get(path).get_data(as_text=True)
        assert 'id="form-dialog"' in body
        assert label in body

    form = client.get("/movements/new", headers=_htmx()).get_data(as_text=True)
    assert 'hx-target="#form-dialog-content"' in form
    assert "data-dialog-close" in form


def test_create_category_with_htmx(client) -> None:
    _login(client)
    response = client.post(
        "/categories",
        data={"name": "Comida"},
        headers=_htmx(),
    )
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    trigger = json.loads(response.headers["HX-Trigger"])
    assert trigger["toast"]["message"] == "Categoría creada"
    assert trigger["closeDialog"] is True
    assert 'hx-swap-oob="innerHTML"' in body

    page = client.get("/categories")
    assert "Comida" in page.get_data(as_text=True)


def test_budget_form_lists_created_categories(client) -> None:
    _login(client)
    client.post("/categories", data={"name": "Comida"}, headers=_htmx())

    page = client.get("/budgets").get_data(as_text=True)
    assert "Nuevo presupuesto" in page
    assert 'id="form-dialog"' in page

    form = client.get("/budgets/new", headers=_htmx()).get_data(as_text=True)
    assert "Comida" in form


def test_create_movement_updates_dashboard(client, app) -> None:
    _login(client)
    client.post("/categories", data={"name": "Comida"}, headers=_htmx())
    category_id = _category_id(app)
    client.post(
        "/budgets",
        data={"category_id": category_id, "period": "2026-12", "amount": "100.00", "view_month": "2026-12"},
        headers=_htmx(),
    )

    response = client.post(
        "/movements",
        data={
            "type": "expense",
            "amount": "25.50",
            "occurred_on": "2026-12-01",
            "category_id": category_id,
            "note": "prueba",
            "view_month": "2026-12",
        },
        headers=_htmx(),
    )
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Movimiento creado" in response.headers["HX-Trigger"]
    assert 'id="movements-panel"' in body
    assert 'id="summary-cards"' in body

    dashboard = client.get("/?month=2026-12").get_data(as_text=True)
    assert "S/ 25.50" in dashboard
    assert "S/ 74.50" in dashboard


def test_invalid_movement_returns_fragment(client, app) -> None:
    _login(client)
    client.post("/categories", data={"name": "Comida"}, headers=_htmx())
    category_id = _category_id(app)

    response = client.post(
        "/movements",
        data={
            "type": "expense",
            "amount": "0",
            "occurred_on": "2026-12-01",
            "category_id": category_id,
            "note": "",
            "view_month": "2026-12",
        },
        headers=_htmx(),
    )
    assert response.status_code == 422
    assert response.headers["X-Error-Fragment"] == "1"
    assert "field-error" in response.get_data(as_text=True)


def test_delete_category_in_use_returns_conflict(client, app) -> None:
    _login(client)
    client.post("/categories", data={"name": "Comida"}, headers=_htmx())
    category_id = _category_id(app)
    client.post(
        "/budgets",
        data={"category_id": category_id, "period": "2026-12", "amount": "100.00", "view_month": "2026-12"},
        headers=_htmx(),
    )

    response = client.delete(f"/categories/{category_id}", headers=_htmx())
    assert response.status_code == 409
    body = response.get_data(as_text=True)
    assert "no se puede borrar" in body
    assert "hx-swap-oob" in body


def test_invalid_month(client) -> None:
    _login(client)
    assert client.get("/movements?month=no-es-mes").status_code == 400

    response = client.get("/movements?month=no-es-mes", headers=_htmx())
    expected = current_month(ZoneInfo("America/Lima")).strftime("%Y-%m")
    assert response.status_code == 200
    assert response.headers["HX-Redirect"].endswith(f"/movements?month={expected}")


def test_csrf_rejects_post_without_token(settings) -> None:
    application = create_app(settings)
    application.config["WTF_CSRF_ENABLED"] = True
    client = application.test_client()

    response = client.post("/login", data={"username": "test", "password": "test"})
    assert response.status_code == 400
