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
La guía de interfaz está en [`DESIGN.md`](DESIGN.md) y el archivo Figma de
referencia es `Practical-UI-design-system-v1.1.0.fig`.

## Desarrollo local

```bash
uv venv
source .venv/bin/activate
uv pip install -e ".[dev]"
npm ci
npm run css:build
cp .env.example .env
docker compose up -d db
alembic upgrade head
flask --app wsgi seed-categories
pytest
flask --app wsgi run --debug
```

Para desarrollo de estilos, deja `npm run css:watch` en otra terminal.
El CSS compilado (`app/static/css/app.css`) está ignorado por git.

La base `finance_test` la crea `deploy/init-test-db.sql` en el primer arranque
del volumen. Si el volumen ya existía, créala a mano:

```bash
docker compose exec -T db psql -U finance -d postgres -c "CREATE DATABASE finance_test"
```
