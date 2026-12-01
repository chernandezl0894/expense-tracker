# Estado del proyecto — Expense Tracker

**Última actualización:** 2026-12-01
**Repo:** https://github.com/chernandezl0894/expense-tracker
**Dominio:** `finance.cristhianjhl.com`
**Spec:** [`docs/superpowers/specs/2026-11-30-expense-tracker-design.md`](docs/superpowers/specs/2026-11-30-expense-tracker-design.md)
**Rama:** `main`
**Último commit:** ver `git log --oneline -1`

## Retomar la sesión

El ID de esta sesión está guardado localmente en `.opencode-session` (ignorado por git):

```bash
cd /home/cristhianjhl/github/chernandezl0894/expense-tracker
git pull
source .venv/bin/activate
opencode -s "$(cat .opencode-session)"
```

Si prefieres abrir una sesión nueva, usa este prompt:

> Lee `PROGRESS.md` y `docs/superpowers/specs/2026-11-30-expense-tracker-design.md`. Confirma el estado y continúa con el Paso 4 (web y UI).

## Resumen

Aplicación web personal para registrar ingresos, gastos y pagos de deuda, con
presupuestos mensuales por categoría que se consumen automáticamente según los
gastos.

- **Backend:** Flask 3 + SQLAlchemy 2 + Alembic + PostgreSQL 17
- **Frontend:** Jinja2 + HTMX 2 (CDN), CSS propio con PostCSS
- **Deploy:** Docker Compose (app + PostgreSQL) detrás del Nginx del host + certbot
- **CI/CD:** GitHub Actions, imagen en GHCR, deploy por SSH (pendiente de configurar)
- **Observabilidad:** `structlog` JSON + access log JSON de Nginx

## Estado actual

| Área                               | Estado                                        |
| ---------------------------------- | --------------------------------------------- |
| Spec técnico                       | ✅ Cerrado tras 5 rondas de revisión          |
| Repo público                       | ✅ Creado, `main` con el spec y el Paso 1     |
| Paso 1: fundaciones                | ✅ Completado                                 |
| CI (lint + tests)                  | ✅ Verde                                      |
| Tests locales                      | ✅ 119 passed, 84.7 % cobertura               |
| DNS                                | ✅ `finance.cristhianjhl.com → 181.215.135.9` |
| Docker en el VPS                   | ✅ `deploy` puede ejecutar `docker ps`        |
| Nginx + certbot                    | ✅ Activo con HTTPS                           |
| Deploy automático                  | ✅ GitHub Actions → GHCR → VPS                |
| Paso 2: datos + categorías/budgets | ✅ Completado                                 |
| Paso 3: movimientos + dashboard    | ✅ Completado                                 |
| Paso 4: web + UI                   | ✅ Completado                                 |
| Paso 5: producción                 | ✅ Desplegado                                 |

## OpenCode

- Config del proyecto: `opencode.json` con `$schema`, modelo por defecto `deepseek/deepseek-flash`.
- MCP `context7`: remoto, conectado (`https://mcp.context7.com/mcp`).
- MCP `figma`: remoto, conectado (`https://mcp.figma.com/mcp`). El archivo de
  referencia es `Practical-UI-design-system-v1.1.0.fig`.
- Si aparece `fatal: could not read Username`, el credential cache de git expiró:
  `git config --local credential.helper '!gh auth git-credential'`.

## Infraestructura

### VPS

- Hostinger, Ubuntu 22.04.5 LTS, 1 vCPU, 3.8 GiB RAM, 40 GB libres.
- IP pública: `181.215.135.9`.
- Docker 29.9.2 + Compose 5.6.1; usuario `deploy` en el grupo `docker`.
- Zona horaria `America/Lima`, swap pendiente de añadir (2 GB recomendados).
- UFW inactivo; solo Nginx publica 80/443. La app irá en `127.0.0.1:8000`.

### Nginx (no tocar los sitios existentes)

Sites activos:

- `afrodita-joyeria.com`
- `ec-shop.store` (proxy a `127.0.0.1:8080`)
- `vault.cristianjhl.com` (¡otro dominio, sin la segunda `h`!)
- `yookie.pe`
- `default`

El site de `finance.cristhianjhl.com` se añadirá en la fase 5:

- `sites-available/finance.cristhianjhl.com` + symlink en `sites-enabled/`.
- `conf.d/00-json-log.conf` con `log_format finance_json`.
- `snippets/finance-security-headers.conf` solo en el server 443.
- `certbot --nginx -d finance.cristhianjhl.com`.
- `nginx -t` **siempre** antes de `systemctl reload nginx`.

### DNS

- Nameservers: `ns1.dns-parking.com`, `ns2.dns-parking.com` (Hostinger).
- Registro `A finance → 181.215.135.9` creado y verificado con `dig`.
- El dominio correcto es **`cristhianjhl.com`**, no `cristianjhl.com`.

## Decisiones cerradas

| Tema          | Decisión                                                                  |
| ------------- | ------------------------------------------------------------------------- |
| PKs           | UUIDv7 generado en Python                                                 |
| Base de datos | PostgreSQL 17, `DECIMAL(14,2)`, `DATE` para fechas de negocio             |
| Dinero        | `Decimal`, PEN, formato `S/ 1,234.56`                                     |
| Budgets       | Por categoría + mes; gastado/restante derivados de movimientos            |
| `transaction` | Registro de pago de deuda; no afecta totales, balance ni budgets          |
| Tests         | Contra PostgreSQL real, `TRUNCATE` entre tests                            |
| Auth          | Un usuario desde env, sesión firmada, rate limit 5/15 min (6.º → 429)     |
| HTMX          | Páginas completas + `hx-select`; mutaciones a slots; errores target-aware |
| CSS           | PostCSS (import, nesting, autoprefixer, cssnano) sin framework            |
| Deploy        | Nginx del host + certbot; app en `127.0.0.1:8000`                         |
| Lint/format   | Ruff, `line-length=120` pero `E501` desactivado                           |
| Logs          | `structlog` JSON + `X-Request-ID` + Nginx JSON                            |

## Paso 1 completado

### Archivos

```text
.github/workflows/ci.yml     # lint + test (Python 3.13, Ruff, pytest)
app/__init__.py              # create_app(), ProxyFix, /healthz (stub)
app/config.py                # Settings tipado, fail-fast
app/extensions.py            # db, csrf
app/logging.py               # structlog JSON + request_id
app/shared/ids.py            # UUIDv7 (RFC 9562)
app/shared/money.py          # parse_amount / format_money
app/shared/periods.py        # parse_month / month_range / current_month
app/shared/errors.py         # DomainError y derivados
app/shared/http.py           # login_required, is_htmx, toasts/errores
tests/                       # 55 tests
pyproject.toml               # deps, Ruff, pytest
.pre-commit-config.yaml      # Ruff lint + format
.env.example                 # variables documentadas
wsgi.py                      # app = create_app()
```

### Verificación

```bash
source .venv/bin/activate
pytest --cov=app --cov-report=term-missing
ruff check .
ruff format --check .
```

Resultado: `55 passed`, cobertura 98.7 %, Ruff limpio.

### Notas

- `/healthz` todavía no consulta la base; se completa en el Paso 2.
- `.env` real **no** existe todavía; `.env.example` tiene placeholders.
- El `venv` local quedó en Python 3.14 (lo eligió `uv`); CI usa 3.13 y el
  proyecto declara `>=3.12`.
- Los tests no necesitan PostgreSQL en esta fase porque no hay modelos.

## Paso 2 completado

Objetivo: PostgreSQL + Alembic + dominio de categorías y budgets, con tests
reales contra PostgreSQL.

### Checklist

- [x] `docker-compose.yml` con `postgres:17-alpine`, volumen `pgdata`,
      healthcheck `pg_isready`, puerto `127.0.0.1:5433:5432`.
- [x] `deploy/init-test-db.sql` para crear `finance_test` en el primer arranque.
- [x] `alembic.ini` y `migrations/env.py` que importen `db.metadata`.
- [x] Baseline con las tablas `categories`, `budgets` y `movements`
      (incluye el modelo `Movement` como metadata, aunque su servicio llegue en el
      Paso 3).
- [x] Modelos SQLAlchemy: `Category`, `Budget`, `Movement`.
- [x] `CategoryRepository` / `CategoryService` (listar, crear, renombrar,
      borrar con protección de uso).
- [x] `BudgetRepository.status_for_period` con filas persistidas + virtuales.
- [x] `BudgetService` (`set` upsert, `update` solo monto, `delete`).
- [x] `flask seed-categories` idempotente.
- [x] `/healthz` con `SELECT 1` y 503 si falla.
- [x] CI: servicio PostgreSQL en `test` y `migrations`; `alembic check`.
- [x] Tests: UUID, dinero, periodos, categorías, budgets, filas virtuales,
      `IntegrityError` 23503/23505 y `22P02`, rollback.
- [x] Actualizar `PROGRESS.md` al terminar.

### Comandos

```bash
docker compose up -d db
alembic upgrade head
flask --app wsgi seed-categories
pytest --cov=app
```

### Riesgos a vigilar

- El `alembic check` falla si los modelos y la migración divergen.
- El baseline debe incluir las tres tablas para que `create_all` de los tests
  y `alembic check` coincidan.
- `TRUNCATE movements, budgets, categories CASCADE` antes de cada test.
- Los servicios hacen `commit()`; el aislamiento es por truncado, no por
  savepoints.

## Paso 3 completado

Objetivo: movimientos y dashboard de solo lectura.

- [x] `MovementType`, `MovementForm`, `MovementFilters`, `Totals`.
- [x] `MovementRepository.list/get/create/update/delete/totals/recent`.
- [x] `MovementService` con validación de tipo, monto, fecha, nota y
      `category_id` (UUID + FK) y rollback.
- [x] `DashboardService.cards(month)` y `summary(month)`.
- [x] Tests de `transaction` excluido, orden del listado, `recent(8)` global,
      mes y filtros.
- [x] Actualizar `PROGRESS.md`.

Los logs de dominio (`movement.created`, etc.) se conectan en la fase 4, cuando
los servicios se instancian con la configuración de la app.

## Paso 4 completado: web y UI

Objetivo: aplicación usable en el navegador con HTMX y el tema oscuro.

- [x] `app/deps.py`: servicios y `LoginRateLimiter` en `app.extensions`.
- [x] Auth: login/logout, CSRF, rate limit y `login_required`.
- [x] Rutas de categorías, budgets, movimientos y dashboard.
- [x] Plantillas `base.html`, páginas y `partials/` con los IDs del spec.
- [x] `app.js`: toasts, `htmx:beforeSwap` y ciclo de formularios.
- [x] Pipeline PostCSS y tokens del tema oscuro/verde.
- [x] Tests de rutas, render, HTMX y auth.
- [x] Commits con CI verde.

### Probar en local

```bash
source .venv/bin/activate
docker compose up -d db
alembic upgrade head
flask --app wsgi seed-categories
npm ci
npm run css:build
flask --app wsgi run --debug
```

Abrir `http://127.0.0.1:5000`. Usuario: `cristhian`. Contraseña: `dev`
(hash de desarrollo en `.env`). Si cambias la clave:

```bash
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('TU_CLAVE'))"
```

## Paso 5 completado: producción

- [x] `Dockerfile` multi-stage (Node para CSS, Python no-root, Gunicorn).
- [x] `docker-compose.yml` de producción: solo `db` + `app`, app en
      `127.0.0.1:8000`, healthchecks.
- [x] `entrypoint.sh` con `alembic upgrade head` + Gunicorn 1 worker/8 threads.
- [x] Site de Nginx + `certbot --nginx` para `finance.cristhianjhl.com`.
- [x] `security-headers.conf`, `00-json-log.conf` y logs JSON.
- [x] Job `docker` (build/push GHCR) y `deploy` por SSH en `ci.yml`.
- [x] `deploy/backup.sh` + cron con `CRON_TZ=America/Lima`.
- [x] Runbook de primer deploy y verificación de `/healthz`.
- [x] Ejecutar el runbook en el VPS (`deploy/README.md`).
- [x] Activar `DEPLOY_ENABLED` y verificar el primer deploy real.

**Producción:** https://finance.cristhianjhl.com

Verificado: `/healthz` → `{"db":"ok","status":"ok"}`, login 200, CSS 200,
headers HSTS/CSP activos y deploy por workflow_dispatch exitoso.

## Post-lanzamiento (2026-12-01)

- **UI con Practical UI**: tokens semánticos, Inter self-hosted, sidebar desktop,
  top bar móvil, formularios de una columna, targets de 48px, foco visible y
  botones destructivos neutros.
- **Brand teal**: `#0f766e` para fills, `#2dd4bf` para links/foco. Se eligió un
  verdoso azulado para no confundirse con el success `#77c7af` del DESIGN.
- **Favicon 🌱**: SVG + PNG de fallback, con fondo teal.
- **Logs de dominio**: `movement.created|updated|deleted`,
  `budget.created|updated|deleted`, `category.created|renamed|deleted` y
  `movements.imported`. Antes solo se logueaba auth.
- **Importador CSV**: plantilla descargable, carga de archivo, validación
  todo-o-nada, creación automática de categorías y reporte de errores por fila.

### Pendientes operativos

- [ ] Cargar categorías iniciales en producción si aún no existen:
      `docker compose exec app flask --app wsgi seed-categories`
- [ ] Confirmar que el cron de backup diario está instalado y probado.
- [ ] Cambiar la contraseña de producción si se reutilizó la de desarrollo.

## Despliegue

Producción activa en **https://finance.cristhianjhl.com**.

- Cada push a `main` construye la imagen, la publica en GHCR y despliega por SSH.
- El deploy copia `docker-compose.yml`, actualiza `APP_IMAGE` al tag
  `sha-<commit>`, ejecuta migraciones en el entrypoint y valida `/healthz`.
- `DEPLOY_ENABLED=true` ya está configurado como variable del repo.
- Runbook y rollback: [`deploy/README.md`](deploy/README.md).

Comandos de operación:

```bash
cd /opt/finance
docker compose ps
docker compose logs --tail=50 app
docker compose exec app flask --app wsgi seed-categories
curl -fsS https://finance.cristhianjhl.com/healthz
```

## Diseño UI (fase 4)

- `DESIGN.md` contiene la guía de *Practical UI* (tokens, tipografía, color,
  accesibilidad).
- Archivo Figma de referencia: `Practical-UI-design-system-v1.1.0.fig`.
- El tema final será oscuro con acento verde; se adaptarán los tokens de
  Practical UI al spec, no se copiarán literalmente.

## Pendientes de infraestructura (fase 5)

- [ ] Crear `APP_PASSWORD_HASH` real con Werkzeug y `.env` de producción.
- [ ] Añadir swap de 2 GB en el VPS.
- [ ] Configurar secrets de GitHub: `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`,
      `VPS_PORT` (opcional), `VPS_PATH`.
- [ ] Generar clave SSH para el deploy y añadir la pública a
      `~deploy/.ssh/authorized_keys`.
- [ ] `docker login ghcr.io` en el VPS con un PAT `read:packages`.
- [ ] Crear el site de Nginx y emitir el certificado con certbot.
- [ ] Crear `docker-compose.yml` de producción (solo `db` + `app`).
- [ ] Probar el health check público y el deploy por push a `main`.
- [ ] Configurar backup diario con `pg_dump` y `CRON_TZ=America/Lima`.

## Comandos útiles

```bash
# Entorno local
source .venv/bin/activate
pytest
ruff check .
ruff format .

# Git / CI
git log --oneline -5
gh run list --limit 5
gh run watch <run-id> --exit-status

# DNS
dig +short A finance.cristhianjhl.com
dig +short NS cristhianjhl.com

# VPS
docker ps
docker compose ps
sudo nginx -t
systemctl status nginx --no-pager

# Generar hash de contraseña
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('TU_CLAVE'))"
```

## Historial de commits relevante

```text
2dc93e6 feat: add CSV template and bulk movement importer
83a34e8 feat: apply Practical UI tokens, sidebar, favicon and domain logs
ae9e22c docs: record phase 5 artifacts and deploy gate
f367d10 feat: add production Docker, Nginx and deploy pipeline
3a69fd8 fix: load categories into the budget form
f82dd60 feat: build HTMX UI with auth, routes and dark theme
c7501bc feat: add movement and dashboard services
d0ac4cc docs: add Practical UI reference and finish phase 2 progress
73182d0 feat: add category and budget services with PostgreSQL tests
```

## Cómo retomar

1. `cd /home/cristhianjhl/github/chernandezl0894/expense-tracker`
2. `git pull`
3. `source .venv/bin/activate`
4. `docker compose up -d db`
5. `opencode -s "$(cat .opencode-session)"`
6. Pide: “Lee PROGRESS.md y continúa con el Paso 5 (producción y despliegue)”.
