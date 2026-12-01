from __future__ import annotations

import io

from sqlalchemy import func, select

from app.categories.models import Category
from app.extensions import db
from app.movements.models import Movement

CSV_OK = (
    "fecha,tipo,categoria,monto,nota\n2026-12-01,gasto,Comida,45.90,Supermercado\n2026-12-02,ingreso,Salario,1000.00,\n"
)


def _login(client):
    return client.post("/login", data={"username": "test", "password": "test"})


def _upload(client, text: str, filename: str = "movimientos.csv"):
    return client.post(
        "/movements/import",
        data={"file": (io.BytesIO(text.encode("utf-8")), filename), "month": "2026-12"},
        content_type="multipart/form-data",
        follow_redirects=True,
    )


def test_template_download(client) -> None:
    _login(client)
    response = client.get("/movements/import/template")

    assert response.status_code == 200
    assert response.headers["Content-Type"].startswith("text/csv")
    assert "plantilla-movimientos.csv" in response.headers["Content-Disposition"]
    assert response.data.startswith(b"\xef\xbb\xbf")
    assert b"fecha,tipo,categoria,monto,nota" in response.data


def test_import_creates_movements_and_categories(client, app) -> None:
    _login(client)
    response = _upload(client, CSV_OK)

    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Importados 2 movimientos" in body
    assert "Categorías creadas: 2" in body

    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Movement)) == 2
        assert db.session.scalar(select(func.count()).select_from(Category)) == 2
        names = set(db.session.scalars(select(Category.name)))
        assert names == {"Comida", "Salario"}


def test_import_is_all_or_nothing(client, app) -> None:
    _login(client)
    csv_text = (
        "fecha,tipo,categoria,monto,nota\n2026-12-01,gasto,Comida,45.90,ok\n2026-12-02,gasto,Comida,no-es-monto,error\n"
    )
    response = _upload(client, csv_text)

    assert response.status_code == 422
    body = response.get_data(as_text=True)
    assert "No se importó nada" in body
    assert "Fila 3" in body

    with app.app_context():
        assert db.session.scalar(select(func.count()).select_from(Movement)) == 0
        assert db.session.scalar(select(func.count()).select_from(Category)) == 0


def test_import_rejects_missing_headers(client) -> None:
    _login(client)
    response = _upload(client, "fecha,tipo,monto\n2026-12-01,gasto,10.00\n")

    assert response.status_code == 422
    assert "Faltan columnas obligatorias" in response.get_data(as_text=True)


def test_import_rejects_non_csv_file(client) -> None:
    _login(client)
    response = _upload(client, CSV_OK, filename="movimientos.txt")

    assert response.status_code == 422
    assert "extensión .csv" in response.get_data(as_text=True)
