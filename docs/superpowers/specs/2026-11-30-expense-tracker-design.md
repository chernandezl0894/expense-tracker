# Expense Tracker — Diseño técnico

**Fecha:** 2026-11-30
**Estado:** aprobado para planificación
**Repo:** `github.com/chernandezl0894/expense-tracker` (público)
**Dominio:** `finance.cristianjhl.com`

## 1. Objetivo

Aplicación web personal para registrar ingresos, gastos y pagos de deuda, con presupuestos mensuales por categoría que se consumen automáticamente según los gastos. Monolito modular en Python, renderizado en servidor con Jinja2 y HTMX, desplegado en un VPS con Docker, CI/CD en GitHub y observabilidad básica mediante logs estructurados.

## 2. Decisiones

| Tema | Decisión |
|---|---|
| Backend | Flask 3 + SQLAlchemy 2 + Alembic |
| Base de datos | PostgreSQL 17 (contenedor), driver `psycopg` 3 |
| PKs | UUIDv7 generado en Python (`app/shared/ids.py`), tipo `Uuid(as_uuid=True)` |
| Frontend | Jinja2 + HTMX 2 desde CDN, CSS propio compilado con PostCSS |
| Auth | Un usuario definido por variables de entorno, sesión firmada |
| Moneda | PEN, `DECIMAL(14,2)`, formato `S/ 1,234.56` |
| Zona horaria | `America/Lima` para "mes actual"; fechas de negocio como `DATE` |
| Deploy | Docker Compose (app + PostgreSQL + Caddy), imagen en GHCR |
| Logs | JSON a stdout con `structlog` + access log JSON de Caddy |
| Calidad | `ruff` (lint + format), `pytest`, `pre-commit` |

### Por qué UUIDv7

Los PK autoincrementales obligan a consultar la base para conocer el id. UUIDv7 permite generarlo en la capa de servicio antes del `INSERT`, mantiene orden cronológico aproximado (mejor localidad en el índice B-tree que UUIDv4) y evita exponer conteos de filas. Se implementa en 12 líneas según RFC 9562, sin dependencias.

## 3. Fuera de alcance y roadmap

No se implementa en v1. Queda documentado para no rediseñar el esquema después:

1. **Cuentas/bancos** (efectivo, débito, tarjeta): tabla `accounts` y `movement.account_id`.
2. **Deudas como entidad**: `debts` con saldo, tasa y cuotas; `transaction.debt_id`. Hoy el pago de deuda es solo un registro.
3. **Presupuestos recurrentes**: copiar budgets de un mes al siguiente con un comando.
4. **Rollover** de saldo sobrante entre meses.
5. **Multi-usuario** y roles: `users` + `owner_id` en todas las tablas; el login actual se sustituye.
6. **Reportes y gráficos** por categoría/tiempo (HTMX + Chart.js o SVG server-side).
7. **Exportación CSV** y respaldo descargable.
8. **Adjuntos** (facturas) en object storage.
9. **Alertas** de presupuesto por email/Telegram.
10. **PWA/offline** y captura rápida.

## 4. Arquitectura

Monolito modular: un solo proceso y una sola base, dividido por dominio. Cada módulo es un paquete con `models`, `repository`, `service`, `routes`. Reglas de dependencia:

```text
routes  →  service  →  repository  →  SQLAlchemy
   ↓           ↓
templates   shared (errores, dinero, periodos, ids)
```

- `routes` solo conoce HTTP: parsea formularios/query, llama a un método de servicio, elige template o parcial y status code.
- `service` ejecuta el caso de uso, valida reglas de negocio y confirma la transacción. Nunca recibe `request`.
- `repository` encapsula consultas; no valida reglas ni hace `commit`.
- Un módulo no importa el `service` de otro. `dashboard` puede leer los repositorios de `budgets` y `movements` porque es un módulo de solo lectura; la alternativa sería duplicar SQL.
- `shared` no importa módulos de dominio.

```text
app/
├─ __init__.py          # create_app(), blueprints, middleware, /healthz
├─ config.py            # Settings desde env, fail-fast
├─ extensions.py        # db = SQLAlchemy(), csrf = CSRFProtect()
├─ logging.py           # structlog JSON + request_id
├─ cli.py               # flask seed-categories
├─ auth/                # routes.py, service.py
├─ categories/          # models.py, repository.py, service.py, routes.py
├─ budgets/             # ídem
├─ movements/           # ídem
├─ dashboard/           # routes.py, service.py, repository.py
├─ shared/              # ids.py, money.py, periods.py, errors.py, http.py
├─ templates/
└─ static/
```

## 5. Modelo de datos

PostgreSQL, `utf8`, PK `uuid`. Sin `ON DELETE CASCADE` en datos históricos.

```sql
CREATE TABLE categories (
    id          uuid PRIMARY KEY,
    name        varchar(80) NOT NULL,
    created_at  timestamptz NOT NULL,
    updated_at  timestamptz NOT NULL
);
CREATE UNIQUE INDEX uq_categories_name_lower ON categories (lower(name));

CREATE TABLE budgets (
    id          uuid PRIMARY KEY,
    category_id uuid NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    period      date NOT NULL,              -- siempre día 1
    amount      numeric(14,2) NOT NULL CHECK (amount > 0),
    created_at  timestamptz NOT NULL,
    updated_at  timestamptz NOT NULL,
    CONSTRAINT uq_budgets_category_period UNIQUE (category_id, period)
);

CREATE TABLE movements (
    id          uuid PRIMARY KEY,
    type        varchar(16) NOT NULL CHECK (type IN ('income','expense','transaction')),
    amount      numeric(14,2) NOT NULL CHECK (amount > 0),
    occurred_on date NOT NULL,
    category_id uuid NOT NULL REFERENCES categories(id) ON DELETE RESTRICT,
    note        varchar(500),
    created_at  timestamptz NOT NULL,
    updated_at  timestamptz NOT NULL
);
CREATE INDEX ix_movements_occurred_on ON movements (occurred_on);
CREATE INDEX ix_movements_type_occurred_on ON movements (type, occurred_on);
CREATE INDEX ix_movements_category_occurred_on ON movements (category_id, occurred_on);
```

Notas de implementación:

- `type` usa `Enum(MovementType, native_enum=False, create_constraint=True)` para que SQLite (tests) y PostgreSQL se comporten igual y las migraciones no tengan que crear/destruir tipos nativos.
- `Uuid(as_uuid=True)` de SQLAlchemy es portable (CHAR(32) en SQLite, `uuid` en PostgreSQL).
- `created_at`/`updated_at` se asignan en Python con `datetime.now(UTC)`; `updated_at` se refresca en cada `UPDATE` del servicio.
- `note` vacía se normaliza a `NULL`.

## 6. Reglas de negocio

### Significado de cada tipo

| Tipo | Totales | Budget | Balance |
|---|---|---|---|
| `income` | suma a ingresos del mes | no aplica | suma |
| `expense` | suma a gastos del mes | consume el budget de su categoría y mes | resta |
| `transaction` | no participa | no participa | no participa |

`transaction` es un registro de pago de deuda (tarjeta, préstamo). Se muestra en el dashboard como total informativo y en la lista de movimientos, pero no altera ingresos, gastos, balance ni budgets. Si en el futuro debe restar de caja, se cambia únicamente `DashboardRepository.summary()`.

### Meses

Un mes `M` se representa por su primer día y se consulta como rango semiabierto `[M, M+1 mes)`. No se usa `LAST_DAY` ni comparaciones de string. El "mes actual" se calcula con `ZoneInfo("America/Lima")`.

### Budget consumido

```sql
SELECT b.id, b.amount, COALESCE(SUM(CASE WHEN m.type = 'expense' THEN m.amount ELSE 0 END), 0) AS spent
FROM budgets b
LEFT JOIN movements m
       ON m.category_id = b.category_id
      AND m.occurred_on >= :start
      AND m.occurred_on < :end
WHERE b.period = :start
GROUP BY b.id, b.amount;
```

- `spent` y `remaining = amount - spent` nunca se guardan: se derivan en cada lectura. Editar o borrar un movimiento actualiza todo sin riesgo de descuadre.
- `remaining` puede ser negativo; la UI lo marca como excedido.
- Un gasto en una categoría sin budget no rompe nada: el dashboard muestra una fila "Sin presupuesto" agrupada por categoría con lo gastado.

### Dinero

- Se parsea desde string aceptando `1234.56` y `1234,56`; se normaliza a `Decimal`, se exige `> 0`, máximo 14 dígitos y 2 decimales.
- Nunca se usa `float`.
- Se formatea con separador de miles y dos decimales: `S/ 1,234.56`.

### Categorías

- Nombre obligatorio, 1–80 caracteres, se recorta. Unicidad case-insensitive vía índice sobre `lower(name)`.
- No se puede borrar una categoría con movimientos o budgets: `ConflictError` con mensaje que indica cuántos registros la usan.
- Los tipos no restringen categorías: una categoría puede usarse para cualquier movimiento.

### Validaciones de formulario

| Campo | Regla |
|---|---|
| `amount` | obligatorio, decimal > 0, ≤ 999,999,999,999.99 |
| `occurred_on` | obligatorio, `YYYY-MM-DD`, entre 2000-01-01 y hoy + 1 año |
| `category_id` | UUID existente |
| `note` | opcional, ≤ 500, recortada, vacía → `None` |
| `period` | `YYYY-MM` en query o form; se guarda como día 1 |

## 7. Módulos e interfaces

### `shared`

- `ids.uuid7() -> UUID`
- `money.parse_amount(raw: str) -> Decimal`, `money.format_pen(value) -> str`
- `periods.parse_month(raw) -> date`, `periods.month_range(day) -> tuple[date, date]`, `periods.current_month() -> date`
- `errors.DomainError(message, field=None)`, `ValidationError`, `ConflictError`, `NotFoundError`
- `http.login_required`, `http.wants_partial()`, `http.toast_response()`

### `auth`

- `AuthService.authenticate(username, password) -> bool` (compara usuario con `hmac.compare_digest` y contraseña con `check_password_hash`).
- Límite de intentos: 5 fallos por IP en 15 minutos, contador en memoria por worker, reiniciado al liberar la ventana.

### `categories`

- `CategoryRepository.list_all()`, `get(id)`, `get_by_name(name)`, `create(name)`, `rename(id, name)`, `delete(id)`, `usage(id) -> tuple[int, int]`
- `CategoryService.create/rename/delete` valida duplicados y uso antes de borrar.
- `flask seed-categories` inserta de forma idempotente: Alimentación, Transporte, Vivienda, Servicios, Ocio, Salud, Educación, Salario, Tarjetas.

### `budgets`

- `BudgetRepository.status_for_period(period) -> list[BudgetStatus]` (budget + spent, incluye fila virtual para gastos sin budget)
- `BudgetRepository.get(id)`, `upsert(category_id, period, amount)`, `update(id, amount)`, `delete(id)`
- `BudgetService.set(...)` hace upsert por `(category_id, period)`; `delete` no valida nada más.
- `BudgetStatus` es un dataclass de lectura: `id`, `category_name`, `amount`, `spent`, `remaining`, `pct`.

### `movements`

- `MovementRepository.list(filters)`, `get(id)`, `create(...)`, `update(...)`, `delete(id)`, `totals(start, end)`, `recent(limit)`
- `MovementService.create/update/delete` valida, normaliza y confirma la transacción. Registra log `movement.created|updated|deleted` con `movement_id` y `type`.

### `dashboard`

- `DashboardService.summary(month) -> MonthSummary` agrega totales, lista de budgets y últimos 8 movimientos.
- `MonthSummary`: `income`, `expense`, `balance`, `debt_payments`, `budgets: list[BudgetStatus]`, `recent: list[Movement]`.

## 8. Rutas y contrato HTMX

| Método | Ruta | Respuesta |
|---|---|---|
| GET | `/login` | página completa |
| POST | `/login` | redirect 303 a `/` o 422 con error |
| POST | `/logout` | redirect 303 a `/login` |
| GET | `/` | dashboard, `?month=YYYY-MM` |
| GET | `/movements` | página con filtros `month`, `type`, `category_id` |
| GET | `/movements/new` | parcial con formulario |
| POST | `/movements` | parcial `movements-panel` + OOB `summary-cards` |
| GET | `/movements/{id}/edit` | parcial con fila editable |
| PUT | `/movements/{id}` | parcial `movements-panel` + OOB `summary-cards` |
| DELETE | `/movements/{id}` | parcial `movements-panel` + OOB `summary-cards` |
| GET | `/budgets` | página, `?month=YYYY-MM` |
| POST | `/budgets` | parcial `budget-table` + OOB `summary-cards` |
| PUT | `/budgets/{id}` | parcial `budget-table` + OOB `summary-cards` |
| DELETE | `/budgets/{id}` | parcial `budget-table` + OOB `summary-cards` |
| GET | `/categories` | página |
| POST | `/categories` | parcial `category-list` |
| PUT | `/categories/{id}` | parcial `category-list` |
| DELETE | `/categories/{id}` | parcial `category-list` o 409 |
| GET | `/healthz` | `{"status":"ok","db":"ok"}` o 503 |

Convenciones:

- Errores de validación devuelven el mismo parcial con status **422**, valores escritos y mensajes por campo. `app/static/js/app.js` escucha `htmx:beforeSwap` y permite el swap en 422.
- Mutaciones exitosas emiten `HX-Trigger: {"toast": {"message": "...", "level": "success"}}` y los listados usan `HX-Push-Url` cuando cambia el filtro de mes.
- `hx-headers` en `<body>` envía `X-CSRFToken`; los formularios sin JS incluyen el token como campo oculto.
- Todas las rutas excepto `/login` y `/healthz` usan `@login_required`; sin sesión redirigen a `/login` (o `HX-Redirect` si la petición es HTMX).
- IDs de parciales estables: `summary-cards`, `movements-panel`, `budget-table`, `category-list`, `movement-form`, `budget-form`.

## 9. UI y pipeline CSS

Tema oscuro, acento verde, sin frameworks CSS.

- Layout: `main` con `max-width` relativa (`min(100% - 2rem, 72rem)`), grid fluido; en móvil la navegación colapsa a barra superior. Sin anchos fijos en px para contenido.
- Tokens en `assets/css/tokens.css`: fondos (`#0b0f0e`, `#121917`, `#1a2420`), texto (`#e6f2ec`), muted, `--primary: #22c55e`, `--primary-strong: #16a34a`, danger, warning, radios, sombras, escala de espaciado con `clamp()`.
- Componentes: tarjetas de resumen, tabla responsive, barra de progreso de budget, badges (ingreso/gasto/deuda/excedido), formularios con foco visible, toast, botones primario/secundario/peligro.
- Accesibilidad: contraste AA, `:focus-visible`, labels asociados, `aria-live` en toasts, HTML semántico.

Pipeline PostCSS:

```text
assets/css/main.css          # @import de tokens, base, layout, components, forms
assets/css/{tokens,base,layout,components,forms}.css
        ↓ postcss-import → postcss-nesting → autoprefixer → cssnano (producción)
app/static/css/app.css       # generado, ignorado por git
```

- `package.json`: `postcss`, `postcss-cli`, `postcss-import`, `postcss-nesting`, `autoprefixer`, `cssnano`; scripts `css:build`, `css:dev`, `css:watch`.
- `browserslist`: `last 2 versions, not dead`.
- Docker compila el CSS en una etapa Node y copia `app.css` a la imagen final; el runtime no lleva Node.
- HTMX 2 se carga desde `unpkg.com` con versión fijada e `integrity` verificado; no hay JavaScript inline.

## 10. Configuración

`app/config.py` expone `Settings.from_env()` y falla al arrancar si falta una variable obligatoria, listando todas las faltantes.

| Variable | Obligatoria | Default | Uso |
|---|---|---|---|
| `SECRET_KEY` | sí | — | firma de sesión y CSRF |
| `DATABASE_URL` | sí | — | `postgresql+psycopg://...` |
| `APP_USERNAME` | sí | — | usuario único |
| `APP_PASSWORD_HASH` | sí | — | hash de `werkzeug.security` |
| `APP_TIMEZONE` | no | `America/Lima` | mes actual |
| `APP_CURRENCY` | no | `PEN` | formato |
| `LOG_LEVEL` | no | `INFO` | structlog |
| `SESSION_COOKIE_SECURE` | no | `true` | false solo en local |
| `DOMAIN` | deploy | — | Caddy |
| `APP_IMAGE` | deploy | — | tag de imagen en compose |

`.env.example` documenta todo; `.env` está en `.gitignore`. El hash se genera con `python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('TU_CLAVE'))"`.

## 11. Seguridad

- Cookie de sesión `HttpOnly`, `Secure` (configurable en local), `SameSite=Lax`, expiración 14 días.
- CSRF global con Flask-WTF en todos los POST/PUT/DELETE; token en header para HTMX.
- Contraseña solo como hash scrypt de Werkzeug; nunca se loguea ni se devuelve.
- Rate limit de login en memoria (5/15 min por IP).
- Headers en Caddy: `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`, CSP `default-src 'self'; script-src 'self' https://unpkg.com; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`.
- Solo Caddy publica 80/443. PostgreSQL y la app quedan en la red interna de Compose.
- Contenedor de la app como usuario no-root (uid 10001) y sin shell de sistema.
- `debug=False` en producción; el `SECRET_KEY` de producción es distinto del local.

## 12. Observabilidad

- `structlog` configurado con `merge_contextvars`, `add_log_level`, `TimeStamper(iso, utc)`, `JSONRenderer` y `ProcessorFormatter` para capturar también logs de Flask/Werkzeug/Gunicorn.
- Middleware por request: genera o propaga `X-Request-ID`, enlaza `request_id`, `http.method`, `http.path`, y al terminar emite `http.request` con `status` y `duration_ms`. Status ≥ 500 en nivel `error`.
- Eventos de dominio: `movement.created`, `movement.updated`, `movement.deleted`, `budget.upserted`, `category.created`, `auth.login_failed`, `auth.login_succeeded`.
- Nunca se loguean contraseñas, hashes ni el cuerpo completo del formulario.
- Caddy escribe access log JSON a `/data/access.log` con rotación (10 MiB, 5 archivos).
- `/healthz` ejecuta `SELECT 1` con timeout corto y responde 200/503; lo usan el healthcheck de Compose y el workflow de deploy.

## 13. Pruebas

`pytest` + `pytest-cov`. Base SQLite en memoria con `StaticPool`, `create_all` por sesión de test y rollback por test. Los tipos usados son portables, por lo que el comportamiento es equivalente a PostgreSQL; la compatibilidad real se valida en CI con una migración sobre PostgreSQL.

Casos mínimos:

1. `uuid7`: versión 7, variante RFC 4122, orden creciente con el tiempo.
2. `parse_amount`: coma y punto, rechazo de cero, negativos, más de 2 decimales, no numérico.
3. `parse_month`/`month_range`: diciembre → enero, mes inválido.
4. Categorías: duplicado case-insensitive, rename, borrado bloqueado con uso.
5. Budgets: upsert idempotente, `spent` con gastos del mes, exclusión de ingresos/transactions, gastos de otro mes, excedido negativo.
6. Movimientos: crear/editar/borrar actualiza totales; validaciones de monto, fecha, categoría y nota.
7. Dashboard: ingresos, gastos, balance, pagos de deuda informativos y fila "sin presupuesto".
8. Auth: login correcto/incorrecto, redirect sin sesión, CSRF ausente → 400, rate limit tras 5 fallos.
9. HTMX: 422 devuelve parcial con errores; mutación exitosa devuelve `HX-Trigger`.
10. `/healthz` 200 con base disponible.

Cobertura objetivo: ≥ 80% en `app/` (sin contar templates).

## 14. CI/CD y despliegue

### Workflows

`ci.yml` (push y pull_request):

1. `lint`: Python 3.13, `pip install -e ".[dev]"`, `ruff check .`, `ruff format --check .`.
2. `test`: `pytest -q --cov=app --cov-report=term-missing`.
3. `migrations`: servicio PostgreSQL 17, `alembic upgrade head` y `alembic downgrade base` contra base vacía.
4. `css`: Node 22, `npm ci`, `npm run css:build` (falla si el pipeline no compila).
5. `docker`: `docker build` sin push (valida Dockerfile en PR).

`deploy.yml` (push a `main`): requiere lint, test, migrations, css y docker.

1. Permisos `contents: read`, `packages: write`; `concurrency: deploy-production` sin cancelar en curso.
2. Login a GHCR con `GITHUB_TOKEN`, buildx y push de `ghcr.io/chernandezl0894/expense-tracker:sha-<sha>` y `:latest`.
3. SSH al VPS con `VPS_SSH_KEY`, actualiza `APP_IMAGE` en `/opt/finance/.env`, `docker compose pull app`, `docker compose up -d --remove-orphans`, `docker image prune -f`.
4. Espera hasta 90 s a `https://finance.cristianjhl.com/healthz`; si no responde 200, el job falla (la imagen anterior sigue disponible para rollback).

Secrets: `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`, `VPS_PORT` (opcional), `VPS_PATH` (default `/opt/finance`).

### VPS

- Ubuntu con Docker Engine + Compose plugin; usuario `deploy` con `sudo` solo para Docker (o grupo `docker`) y clave SSH dedicada sin passphrase.
- `/opt/finance/`: `docker-compose.yml`, `Caddyfile`, `.env`, `backups/`.
- `docker login ghcr.io` con PAT `read:packages` guardado en `~/.docker/config.json` del usuario `deploy`.
- DNS: `A finance → IP`; Caddy obtiene y renueva el certificado automáticamente.
- Compose: `db` (postgres:17-alpine, volumen `pgdata`, healthcheck `pg_isready`, sin puertos publicados), `app` (imagen GHCR, `env_file`, `depends_on: db healthy`), `caddy` (80/443, volúmenes `caddy_data`, `caddy_config`).
- `compose.override.yml` para desarrollo: build local, bind mount del código, PostgreSQL en `127.0.0.1:5433`, Flask debug.
- Migraciones: `entrypoint.sh` ejecuta `alembic upgrade head` y luego `gunicorn --workers 2 --threads 4 --bind 0.0.0.0:8000 wsgi:app`. Una sola réplica, por lo que no hay carrera de migraciones.

## 15. Operación

- **Backup:** `deploy/backup.sh` ejecuta `pg_dump` comprimido a `/opt/finance/backups/`, retención 14 días; cron diario 03:15 `America/Lima`.
- **Restauración documentada:** `gunzip -c archivo.sql.gz | docker compose exec -T db psql -U finance finance`.
- **Rollback:** editar `APP_IMAGE` con el tag `sha-<anterior>`, `docker compose up -d app`.
- **Rotación de logs:** Docker `json-file` con `max-size: 10m`, `max-file: 3`; Caddy rota por tamaño.

## 16. Criterios de aceptación

1. Con el stack levantado en local, se puede iniciar sesión, crear categorías, un budget mensual y movimientos de los tres tipos.
2. El budget muestra gastado/restante correctos y se actualiza al crear, editar o borrar un gasto, sin jobs ni recálculos manuales.
3. `transaction` no altera ingresos, gastos, balance ni budgets, pero aparece listada y sumada aparte.
4. Un gasto sin budget aparece como "sin presupuesto" y no rompe el dashboard.
5. Rutas privadas redirigen a `/login`; POST sin CSRF se rechaza; 5 intentos fallidos bloquean 15 minutos.
6. `ruff check`, `ruff format --check`, `pytest` y `npm run css:build` pasan en CI.
7. Push a `main` publica imagen en GHCR y actualiza el VPS; `https://finance.cristianjhl.com` responde con TLS válido y `/healthz` en 200.
8. Los logs de la app salen en JSON con `request_id`, `status` y `duration_ms`; `docker compose logs app` es parseable línea a línea.
