from __future__ import annotations

import json

import pytest

from app import create_app
from app.shared.http import error_toast, error_with_partial, login_required, toast_response


@pytest.fixture
def http_app(settings):
    application = create_app(settings)
    application.config["WTF_CSRF_ENABLED"] = False
    return application


@pytest.fixture
def http_client(http_app):
    return http_app.test_client()


def test_login_required_redirects_to_login(http_app, http_client) -> None:
    @http_app.get("/private")
    @login_required
    def private():
        return "private"

    response = http_client.get("/private")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_login_required_uses_hx_redirect_for_htmx(http_app, http_client) -> None:
    @http_app.get("/private-htmx")
    @login_required
    def private():
        return "private"

    response = http_client.get("/private-htmx", headers={"HX-Request": "true"})
    assert response.status_code == 200
    assert response.headers["HX-Redirect"].endswith("/login")


def test_toast_response_sets_trigger(http_app, http_client) -> None:
    @http_app.get("/toast")
    def toast():
        return toast_response("<div>ok</div>", "guardado", "success")

    response = http_client.get("/toast")
    assert response.get_data(as_text=True) == "<div>ok</div>"
    assert "guardado" in response.headers["HX-Trigger"]


def test_toast_response_can_close_dialog(http_app, http_client) -> None:
    @http_app.get("/toast-close")
    def toast():
        return toast_response("<div>ok</div>", "guardado", close_dialog=True)

    response = http_client.get("/toast-close")
    payload = json.loads(response.headers["HX-Trigger"])
    assert payload["closeDialog"] is True


def test_error_toast_retargets_and_marks_fragment(http_app, http_client) -> None:
    @http_app.get("/error-toast")
    def error():
        return error_toast("boom", 500)

    response = http_client.get("/error-toast")
    assert response.status_code == 500
    assert response.headers["HX-Retarget"] == "#toast-root"
    assert response.headers["HX-Reswap"] == "innerHTML"
    assert response.headers["X-Error-Fragment"] == "1"


def test_error_with_partial_adds_oob_toast(http_app, http_client) -> None:
    @http_app.get("/error-partial")
    def error():
        return error_with_partial('<div id="list">x</div>', "conflicto", 409)

    response = http_client.get("/error-partial")
    assert response.status_code == 409
    body = response.get_data(as_text=True)
    assert '<div id="list">x</div>' in body
    assert "hx-swap-oob" in body
    assert response.headers["X-Error-Fragment"] == "1"
