# Expense Tracker

Aplicación web personal para registrar ingresos, gastos y pagos de deuda, con
presupuestos mensuales por categoría que se consumen automáticamente según los
gastos.

- Python 3.12+ / Flask 3 / SQLAlchemy 2 / PostgreSQL 17
- Jinja2 + HTMX, CSS propio compilado con PostCSS
- Docker Compose en el VPS, Nginx + certbot como proxy
- CI/CD con GitHub Actions y logs JSON estructurados

El diseño técnico completo vive en
[`docs/superpowers/specs/2026-11-30-expense-tracker-design.md`](docs/superpowers/specs/2026-11-30-expense-tracker-design.md).
El estado de avance y los pendientes están en [`PROGRESS.md`](PROGRESS.md).

## Desarrollo local

```bash
uv venv
source .venv/bin/activate
uv pip install -e ".[dev]"
cp .env.example .env
pytest
flask --app wsgi run --debug
```

El arranque de la aplicación y la base de datos se completan en las fases
siguientes del plan.
