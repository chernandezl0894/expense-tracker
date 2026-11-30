# Expense Tracker — Diseño técnico

**Fecha:** 2026-11-30
**Estado:** aprobado para planificación (revisión 2, hallazgos del spec review incorporados)
**Repo:** `github.com/chernandezl0894/expense-tracker` (público)
**Dominio:** `finance.cristianjhl.com`

## 1. Objetivo

Aplicación web personal para registrar ingresos, gastos y pagos de deuda, con presupuestos mensuales por categoría que se consumen automáticamente según los gastos. Monolito modular en Python, renderizado en servidor con Jinja2 y HTMX, desplegado en un VPS con Docker, CI/CD en GitHub y observabilidad mediante logs estructurados.

## 2. Decisiones

| Tema | Decisión |
|---|---|
| Backend | Flask 3 + SQLAlchemy 2 + Alembic |
| Base de datos | PostgreSQL 17 (contenedor), driver `psycopg` 3 |
| PKs | UUIDv7 generado en Python (`app/shared/ids.py`), tipo `Uuid(as_uuid=True)` |
| Frontend | Jinja2 + HTMX 2 desde CDN, CSS propio compilado con PostCSS |
| Auth | Un usuario definido por variables de entorno, sesión firmada |
| Moneda | PEN por defecto, `DECIMAL(14,2)`, formato `S/ 1,234.56` |
| Zona horaria | `America/Lima` por defecto para "mes actual"; fechas de negocio como `DATE` |
| Deploy | Docker Compose (app + PostgreSQL + Caddy), imagen en GHCR |
| Runtime | Gunicorn, **1 worker con 8 threads**, detrás de Caddy |
| Logs | JSON a stdout con `structlog` + access log JSON de Caddy |
| Tests | `pytest` contra **PostgreSQL real**, misma versión que producción |
| Calidad | `ruff` (lint + format), `pytest`, `pre-commit`, `alembic check` |

### Por qué UUIDv7

Los PK autoincrementales obligan a consultar la base para conocer el id. UUIDv7 permite generarlo antes del `INSERT`, mantiene orden cronológico aproximado (mejor localidad en el índice B-tree que UUIDv4) y no expone conteos de filas. Se implementa en `app/shared/ids.py` según RFC 9562, sin dependencias, con un parámetro `ts_ms` inyectable para tests deterministas.

### Por qué un solo worker

El servidor es personal y de un solo usuario. Un worker con 8 threads elimina la contención de escritura de Gunicorn y hace determinista el rate limit de login en memoria (ver §11). Si más adelante se escala, el rate limit se mueve a PostgreSQL y se suben los workers.

## 3. Fuera de alcance y roadmap

No se implementa en v1. Queda documentado para no rediseñar el esquema después:

1. **Cuentas/bancos** (efectivo, débito, tarjeta): tabla `accounts` y `movement.account_id`.
2. **Deudas como entidad**: `debts` con saldo, tasa y cuotas; `transaction.debt_id`. Hoy el pago de deuda es solo un registro.
3. **Presupuestos recurrentes**: copiar budgets de un mes al siguiente con un comando.
4. **Rollover** de saldo sobrante entre meses.
5. **Multi-usuario** y roles: `users` + `owner_id` en todas las tablas; se sustituye el login actual.
6. **Reportes y gráficos** por categoría/tiempo (SVG server-side o Chart.js).
7. **Exportación CSV** y respaldo descargable.
8. **Adjuntos** (facturas) en object storage.
9. **Alertas** de presupuesto por email/Telegram.
10. **PWA/offline** y captura rápida.

## 4. Arquitectura

Monolito modular: un proceso y una base, dividido por dominio. Cada módulo es un paquete con `models`, `repository`, `service`, `routes`. Reglas de dependencia:

```text
routes  →  service  →  repository  →  SQLAlchemy
   ↓           ↓
templates   shared (errores, dinero, periodos, ids)
```

- `routes` solo conoce HTTP: parsea formularios/query, llama a un método de servicio, elige template o parcial y status code.
- `service` ejecuta el caso de uso, valida reglas y **confirma la transacción**. Nunca recibe `request`.
- `repository` encapsula consultas; no valida reglas ni hace `commit`.
- Un módulo no importa el `service` de otro. `dashboard` es de solo lectura y compone los repositorios de `movements` y `budgets`; no tiene repositorio propio ni duplica SQL.
- `shared` no importa módulos de dominio.

```text
expense-tracker/
├─ .github/workflows/{ci.yml,deploy.yml}
├─ app/
│  ├─ __init__.py          # create_app(), blueprints, ProxyFix, handlers, /healthz
│  ├─ config.py            # Settings desde env, fail-fast
│  ├─ extensions.py        # db, csrf
│  ├─ logging.py           # structlog JSON + request_id
│  ├─ cli.py               # flask seed-categories
│  ├─ auth/                # routes.py, service.py
│  ├─ categories/          # models.py, repository.py, service.py, routes.py
│  ├─ budgets/             # ídem
│  ├─ movements/           # ídem
│  ├─ dashboard/           # routes.py, service.py
│  ├─ shared/              # ids.py, money.py, periods.py, errors.py, http.py
│  ├─ templates/
│  └─ static/
├─ assets/css/             # fuente PostCSS
├─ migrations/             # Alembic (env.py, versions/)
├─ tests/
├─ deploy/                 # Caddyfile, backup.sh, init-test-db.sql
├─ alembic.ini
├─ wsgi.py                 # app = create_app()
├─ Dockerfile
├─ docker-compose.yml
├─ docker-compose.override.yml
├─ entrypoint.sh
├─ package.json
├─ package-lock.json
├─ postcss.config.js
├─ pyproject.toml
├─ .env.example
└─ README.md
```

## 5. Modelo de datos

PostgreSQL 17, `utf8`, PK `uuid`. Sin `ON DELETE CASCADE` en datos históricos.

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
    CONSTRAINT ck_budgets_period_first_day CHECK (EXTRACT(DAY FROM period) = 1),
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

- `type` usa `Enum(MovementType, native_enum=False, create_constraint=True, length=16)` para que el CHECK lo cree Alembic sin tipos nativos que migrar.
- `Uuid(as_uuid=True)` de SQLAlchemy mapea a `uuid` nativo en PostgreSQL.
- `created_at`/`updated_at` se asignan en Python con `datetime.now(UTC)`; `updated_at` se refresca en cada `UPDATE` del servicio.
- `note` vacía se normaliza a `NULL`.
- El CHECK del día 1 es específico de PostgreSQL y es válido porque los tests corren contra PostgreSQL (§13).

## 6. Reglas de negocio

### Significado de cada tipo

| Tipo | Totales | Budget | Balance |
|---|---|---|---|
| `income` | suma a ingresos del mes | no aplica | suma |
| `expense` | suma a gastos del mes | consume el budget de su categoría y mes | resta |
| `transaction` | no participa | no participa | no participa |

Definiciones únicas para UI y tests:

- `income` = suma de movimientos `income` del mes.
- `expense` = suma de movimientos `expense` del mes.
- `debt_payments` = suma de movimientos `transaction` del mes. Se muestra como informativo, **siempre positivo**, y no entra en ninguna otra fórmula.
- `balance` = `income - expense`. `transaction` no participa.
- `remaining` = `amount - spent` de un budget; puede ser negativo.

`transaction` es un registro de pago de deuda (tarjeta, préstamo). Si en el futuro debe restar de caja, el único punto a cambiar es `MovementRepository.totals()` y la regla `balance` de este documento.

### Meses

Un mes `M` se representa por su primer día y se consulta como rango semiabierto `[M, M+1 mes)`. No se usa `LAST_DAY` ni comparaciones de string. El "mes actual" se calcula con `ZoneInfo(settings.timezone)`.

### Budget consumido

```sql
SELECT b.id, b.category_id, b.amount,
       COALESCE(SUM(CASE WHEN m.type = 'expense' THEN m.amount ELSE 0 END), 0) AS spent
FROM budgets b
LEFT JOIN movements m
       ON m.category_id = b.category_id
      AND m.occurred_on >= :start
      AND m.occurred_on < :end
WHERE b.period = :start
GROUP BY b.id, b.category_id, b.amount;
```

- `spent` y `remaining` nunca se guardan: se derivan en cada lectura. Editar o borrar un movimiento actualiza todo sin descuadres.
- Un gasto en una categoría sin budget genera una **fila virtual por categoría** (no un agregado único): `budget_id = NULL`, `amount = NULL`, `remaining = NULL`, `pct = NULL`, `is_virtual = true`. Es de solo lectura y no ofrece acciones de edición/borrado.
- Las filas virtuales se obtienen con una segunda consulta: categorías con `SUM(expense)` del mes > 0 y sin fila en `budgets` para ese `period`. El servicio concatena y ordena por nombre de categoría.

### Dinero

- Se parsea desde string aceptando **un** separador decimal: `1234.56` o `1234,56`. Se rechaza cualquier entrada con ambos separadores (`1,234.56`), con mensaje "usa 1234.56".
- Se exige `Decimal > 0`, máximo 14 dígitos totales y 2 decimales; nunca `float`.
- Formato de salida: símbolo según `APP_CURRENCY` (PEN `S/`, USD `$`, EUR `€`), separador de miles y 2 decimales: `S/ 1,234.56`.

### Categorías

- Nombre obligatorio, 1–80 caracteres, recortado. Unicidad case-insensitive vía índice sobre `lower(name)`.
- No se puede borrar una categoría con movimientos o budgets: `ConflictError` que indica cuántos registros la usan.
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

```python
ids.uuid7(ts_ms: int | None = None) -> UUID
money.parse_amount(raw: str) -> Decimal
money.format_money(value: Decimal, settings: Settings) -> str
periods.parse_month(raw: str) -> date
periods.month_range(day: date) -> tuple[date, date]
periods.current_month(tz: ZoneInfo) -> date
errors.DomainError(message: str, field: str | None = None)
errors.ValidationError / ConflictError / NotFoundError
http.login_required(view)
http.is_htmx() -> bool
http.toast_response(html: str, message: str, level: str = "success", status: int = 200) -> Response
```

`toast_response` devuelve `html` y añade `HX-Trigger: {"toast": {"message": ..., "level": ...}}`. Para respuestas de error HTMX se usa `partials/toast.html` con `hx-swap-oob`, que no depende de que htmx procese headers en 4xx/5xx.

### `auth`

- `AuthService.authenticate(username, password) -> bool`: usuario con `hmac.compare_digest`, contraseña con `check_password_hash`.
- Rate limit: 5 fallos por IP en 15 minutos, `dict[str, deque[float]]` protegido con `threading.Lock`, ventana deslizante, éxito limpia el contador. Determinista gracias al worker único. Al superar el límite: `429` con `Retry-After` y la página de login mostrando el mensaje.
- La IP real llega por `ProxyFix(x_for=1, x_proto=1, x_host=1)` porque solo Caddy puede alcanzar la app (§11).

### `categories`

- `CategoryRepository.list_all()`, `get(id)`, `get_by_name(name)`, `create(name)`, `rename(id, name)`, `delete(id)`, `usage(id) -> tuple[int, int]` (movimientos, budgets).
- `CategoryService.create/rename/delete` valida duplicados y uso antes de borrar.
- `flask seed-categories` inserta de forma idempotente: Alimentación, Transporte, Vivienda, Servicios, Ocio, Salud, Educación, Salario, Tarjetas.

### `budgets`

```python
@dataclass(frozen=True)
class BudgetStatus:
    category_id: UUID
    category_name: str
    spent: Decimal
    budget_id: UUID | None
    amount: Decimal | None
    remaining: Decimal | None
    pct: int | None          # 0..∞, redondeado; None en filas virtuales
    is_virtual: bool
    over_budget: bool        # remaining < 0
```

- `BudgetRepository.status_for_period(period) -> list[BudgetStatus]` (persistidos + virtuales, ordenados por categoría).
- `BudgetRepository.get(id)`, `upsert(category_id, period, amount)`, `update(id, amount)`, `delete(id)`.
- `BudgetService.set(...)` hace upsert por `(category_id, period)`; `delete` solo aplica a filas persistidas.

### `movements`

```python
@dataclass(frozen=True)
class MovementFilters:
    month: date
    type: MovementType | None = None
    category_id: UUID | None = None

@dataclass(frozen=True)
class Totals:
    income: Decimal
    expense: Decimal
    debt_payments: Decimal
    @property
    def balance(self) -> Decimal: ...
```

- `MovementRepository.list(filters, limit: int = 200) -> list[Movement]` ordenado por `occurred_on DESC, created_at DESC`.
- `MovementRepository.get(id)`, `create(...)`, `update(...)`, `delete(id)`, `totals(start, end) -> Totals`, `recent(limit) -> list[Movement]`.
- `MovementService.create/update/delete` valida, normaliza y confirma. Registra `movement.created|updated|deleted` con `movement_id` y `type`.

### `dashboard`

- `DashboardService.summary(month) -> MonthSummary` compone `MovementRepository.totals()`, `BudgetRepository.status_for_period()` y `MovementRepository.recent(8)`.
- `MonthSummary`: `income`, `expense`, `balance`, `debt_payments`, `budgets: list[BudgetStatus]`, `recent: list[Movement]`.

## 8. Rutas y contrato HTMX

| Método | Ruta | Respuesta |
|---|---|---|
| GET | `/login` | página completa |
| POST | `/login` | redirect 303 a `/` o 422/429 con la página de login |
| POST | `/logout` | redirect 303 a `/login` |
| GET | `/` | página completa del dashboard, `?month=YYYY-MM` |
| GET | `/movements` | página completa, filtros `month`, `type`, `category_id` |
| GET | `/movements/new` | parcial `movement-form` |
| POST | `/movements` | parcial `movements-panel` + OOB `summary-cards` + OOB reset de `movement-form-slot` |
| GET | `/movements/{id}/edit` | parcial con fila editable |
| PUT | `/movements/{id}` | parcial `movements-panel` + OOB `summary-cards` |
| DELETE | `/movements/{id}` | parcial `movements-panel` + OOB `summary-cards` |
| GET | `/budgets` | página completa, `?month=YYYY-MM` |
| POST | `/budgets` | parcial `budget-table` |
| PUT | `/budgets/{id}` | parcial `budget-table` |
| DELETE | `/budgets/{id}` | parcial `budget-table` |
| GET | `/categories` | página completa |
| POST | `/categories` | parcial `category-list` |
| PUT | `/categories/{id}` | parcial `category-list` |
| DELETE | `/categories/{id}` | parcial `category-list` o 409 con el mismo parcial + toast |
| GET | `/healthz` | `{"status":"ok","db":"ok"}` o 503 |

### Navegación y filtros (GET)

Las páginas siempre devuelven el documento completo (URLs compartibles). La navegación HTMX usa `hx-select` para extraer el fragmento:

```html
<select name="month"
        hx-get="/movements"
        hx-target="#movements-panel"
        hx-select="#movements-panel"
        hx-swap="outerHTML"
        hx-push-url="true">
```

Igual para el selector de mes del dashboard (`hx-select="#dashboard-content"`) y para el formulario de filtros. No existe `wants_partial()`: las rutas de página nunca intentan adivinar el contexto.

### Layout y targets

`/` y `/movements` incluyen `#summary-cards` (mismo parcial). `/movements` se estructura así:

```html
<div id="summary-cards">…</div>
<div id="movement-form-slot"><div id="movement-form">…</div></div>
<section id="movements-panel">…filtros + tabla…</section>
```

- Crear: formulario en `#movement-form-slot`, `hx-post="/movements" hx-target="#movements-panel" hx-swap="outerHTML"`. La respuesta reemplaza el panel, refresca las tarjetas por OOB y devuelve el formulario vacío por OOB.
- Editar: la fila se sustituye por `GET /movements/{id}/edit`; el `PUT` apunta igual a `#movements-panel`.
- Borrar: `hx-delete` sobre `#movements-panel`.
- `/budgets` incluye `#budget-table`; sus mutaciones solo reemplazan esa tabla porque no alteran ingresos/gastos/balance.
- Los formularios nuevos se abren con `hx-get` hacia su slot y se cierran con `hx-get` a un parcial vacío.

### Errores

| Error | Status | Sin HTMX | Con HTMX |
|---|---|---|---|
| `ValidationError` | 422 | formulario completo con errores | mismo parcial con errores por campo |
| `ConflictError` | 409 | página de error con mensaje | parcial afectado + `partials/toast.html` OOB |
| `NotFoundError` | 404 | página 404 | parcial afectado + toast OOB |
| `CSRFError` | 400 | página 400 | toast OOB |
| Rate limit login | 429 | página de login con mensaje y `Retry-After` | no aplica (login es full page) |
| Excepción no controlada | 500 | `errors/500.html` con `request_id` | toast OOB genérico; traza en logs |

`app/static/js/app.js` escucha `htmx:beforeSwap` y permite el swap para respuestas HTML con status `400, 404, 409, 422, 500`; así los parciales de error se muestran en su target. Los éxitos usan `HX-Trigger` para el toast, y los errores HTMX usan el parcial OOB, sin depender de headers en respuestas de error.

- Sin sesión: `login_required` redirige a `/login`; si es HTMX, responde `HX-Redirect`.
- IDs estables: `summary-cards`, `dashboard-content`, `movement-form-slot`, `movement-form`, `movements-panel`, `budget-table`, `category-list`, `toast-root`.

## 9. UI y pipeline CSS

Tema oscuro, acento verde, sin frameworks CSS.

- Layout: `main` con `width: min(100% - 2rem, 72rem)`, grid fluido; en móvil la navegación colapsa a barra superior. Sin anchos fijos en px para contenido.
- Tokens en `assets/css/tokens.css`: fondos (`#0b0f0e`, `#121917`, `#1a2420`), texto (`#e6f2ec`), muted, `--primary: #22c55e`, `--primary-strong: #16a34a`, danger, warning, radios, sombras, escala de espaciado con `clamp()`.
- Componentes: tarjetas de resumen, tabla responsive, barra de budget, badges (ingreso/gasto/deuda/excedido), formularios con foco visible, toast, botones primario/secundario/peligro.
- **Barra de budget con `<progress value="{spent}" max="{amount}">`**, estilada con `accent-color` y pseudo-elementos. No se usan `style="width: …"` inline: así el componente funciona con la CSP de §11. Clase `is-over` cuando `over_budget`.
- Accesibilidad: contraste AA, `:focus-visible`, labels asociados, `aria-live="polite"` en toasts, HTML semántico, `<progress>` con `aria-label`.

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
- HTMX 2 se carga desde `unpkg.com` con versión fijada e `integrity` verificado; no hay JavaScript inline. `app.js` (externo) configura toasts, `htmx:beforeSwap` y el cierre de formularios.

## 10. Configuración

`app/config.py` expone `Settings.from_env()` y falla al arrancar si falta una variable obligatoria, listando todas las faltantes.

| Variable | Obligatoria | Default | Uso |
|---|---|---|---|
| `SECRET_KEY` | sí | — | firma de sesión y CSRF |
| `DATABASE_URL` | sí | — | `postgresql+psycopg://...` |
| `APP_USERNAME` | sí | — | usuario único |
| `APP_PASSWORD_HASH` | sí | — | hash de `werkzeug.security` |
| `APP_TIMEZONE` | no | `America/Lima` | mes actual |
| `APP_CURRENCY` | no | `PEN` | símbolo y formato |
| `LOG_LEVEL` | no | `INFO` | structlog |
| `SESSION_COOKIE_SECURE` | no | `true` | false solo en local |
| `DOMAIN` | deploy | — | Caddy |
| `APP_IMAGE` | deploy | — | tag de imagen en compose |
| `TEST_DATABASE_URL` | tests | — | base `finance_test` |

`APP_TIMEZONE` alimenta `current_month()` y `APP_CURRENCY` alimenta `format_money()`; ninguna está hardcodeada en servicios. `.env.example` documenta todo; `.env` está en `.gitignore`. El hash se genera con `python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('TU_CLAVE'))"`.

Dependencias de runtime incluyen `tzdata` (PyPI) para que `ZoneInfo("America/Lima")` funcione en `python:3.13-slim` aunque la imagen no traiga la base de zonas horarias.

## 11. Seguridad

- Cookie de sesión `HttpOnly`, `Secure` (configurable en local), `SameSite=Lax`, expiración 14 días.
- CSRF global con Flask-WTF en POST/PUT/DELETE; token en header `X-CSRFToken` vía `hx-headers` y campo oculto en formularios sin JS.
- Contraseña solo como hash scrypt de Werkzeug; nunca se loguea ni se devuelve.
- Rate limit de login determinista: 1 worker, contador en memoria, 5 fallos/15 min por IP real. Reinicio del contenedor limpia contadores (documentado y aceptable para uso personal).
- `ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)`: Caddy es el único origen posible de la app, así que confiar en un salto es seguro. Sin esto, todas las IPs serían la del proxy.
- Headers en Caddy: `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`, CSP:
  `default-src 'self'; script-src 'self' https://unpkg.com; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`.
  `style-src 'unsafe-inline'` es una excepción deliberada: htmx inyecta un `<style>` para sus indicadores y no hay estilos controlados por el usuario; `script-src` permanece estricto y el CSS de la app es externo.
- Solo Caddy publica 80/443. PostgreSQL y la app quedan en la red interna de Compose.
- Contenedor de la app como usuario no-root (uid 10001) y sin shell de sistema.
- `debug=False` en producción; `SECRET_KEY` de producción distinto del local.

## 12. Observabilidad

- `structlog` con `merge_contextvars`, `add_log_level`, `TimeStamper(iso, utc)`, `JSONRenderer` y `ProcessorFormatter` para capturar también logs de Flask/Werkzeug/Gunicorn.
- Middleware por request: genera o propaga `X-Request-ID`, enlaza `request_id`, `http.method`, `http.path`, y al terminar emite `http.request` con `status` y `duration_ms`. Status ≥ 500 en nivel `error`.
- Eventos de dominio: `movement.created`, `movement.updated`, `movement.deleted`, `budget.upserted`, `category.created`, `auth.login_failed`, `auth.login_succeeded`, `auth.rate_limited`.
- Nunca se loguean contraseñas, hashes ni el cuerpo completo del formulario.
- Caddy escribe access log JSON a `/data/access.log` con rotación (10 MiB, 5 archivos).
- `/healthz` ejecuta `SELECT 1` con timeout corto y responde 200/503; lo usan el healthcheck de Compose y el workflow de deploy.

## 13. Pruebas

`pytest` + `pytest-cov` **contra PostgreSQL 17**, el mismo motor de producción. No se usa SQLite: así se validan UUID nativos, `NUMERIC` exacto, FKs `RESTRICT`, CHECKs y el índice funcional `lower(name)`.

- `TEST_DATABASE_URL` apunta a `finance_test` (local: contenedor `db`; CI: servicio de PostgreSQL).
- Una fixture de sesión ejecuta `Base.metadata.create_all`.
- Aislamiento: antes de cada test `TRUNCATE movements, budgets, categories CASCADE`. Funciona con los `commit()` de los servicios y no requiere savepoints.
- Migraciones: en CI se corre `alembic upgrade head`, `alembic check` (sin drift entre modelos y migraciones) y `alembic downgrade base` sobre una base vacía.

Casos mínimos:

1. `uuid7`: versión 7, variante RFC 4122, orden estricto con `ts_ms` inyectado.
2. `parse_amount`: coma, punto, ambos rechazados, cero, negativos, > 2 decimales, no numérico.
3. `parse_month`/`month_range`: diciembre → enero, mes inválido.
4. Categorías: duplicado case-insensitive (incluye índice `lower`), rename, borrado bloqueado con uso.
5. Budgets: upsert idempotente; `spent` con gastos del mes; exclusión de ingresos/transactions; gastos de otro mes; excedido negativo; fila virtual por categoría.
6. Movimientos: crear/editar/borrar actualiza totales; validaciones de monto, fecha, categoría y nota.
7. Dashboard: ingresos, gastos, `balance = income - expense`, `debt_payments` informativo y fila sin presupuesto.
8. Auth: login correcto/incorrecto, redirect sin sesión, CSRF ausente → 400, rate limit → 429 tras 5 fallos.
9. Rutas HTMX: 422 con errores inline; 409 al borrar categoría en uso con toast; 404; éxito con `HX-Trigger`; `hx-select` devuelve documento completo en GET.
10. `/healthz` 200 con base disponible y 503 si falla la conexión.
11. CRUD de rutas para categorías, budgets y movimientos (no solo servicios).

Cobertura objetivo: ≥ 80% en `app/` (sin templates).

## 14. CI/CD y despliegue

### Workflows

`ci.yml` (push y pull_request):

1. `lint`: Python 3.13, `pip install -e ".[dev]"`, `ruff check .`, `ruff format --check .`.
2. `test`: servicio PostgreSQL 17 (`POSTGRES_DB=finance_test`), `pytest -q --cov=app --cov-report=term-missing`.
3. `migrations`: `alembic upgrade head`, `alembic check`, `alembic downgrade base`.
4. `css`: Node 22, `npm ci`, `npm run css:build`.
5. `docker`: `docker build` sin push (valida Dockerfile en PR).

`deploy.yml` (push a `main`): requiere lint, test, migrations, css y docker.

1. Permisos `contents: read`, `packages: write`; `concurrency: deploy-production` sin cancelar en curso.
2. Login a GHCR con `GITHUB_TOKEN`, buildx y push de `ghcr.io/chernandezl0894/expense-tracker:sha-<sha>` y `:latest`.
3. SSH al VPS con `VPS_SSH_KEY`, actualiza `APP_IMAGE` en `/opt/finance/.env`, `docker compose pull app`, `docker compose up -d --remove-orphans`, `docker image prune -f`.
4. Espera hasta 90 s a `https://finance.cristianjhl.com/healthz`; si no responde 200, el job falla y queda el tag anterior para rollback.

Secrets: `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`, `VPS_PORT` (opcional), `VPS_PATH` (default `/opt/finance`).

### VPS

- Ubuntu con Docker Engine + Compose plugin; usuario `deploy` en el grupo `docker` y clave SSH dedicada sin passphrase.
- `/opt/finance/`: `docker-compose.yml`, `Caddyfile`, `.env`, `backups/`.
- `docker login ghcr.io` con PAT `read:packages` guardado en `~/.docker/config.json` del usuario `deploy`.
- DNS: `A finance → IP`; Caddy obtiene y renueva el certificado automáticamente.
- Compose: `db` (postgres:17-alpine, volumen `pgdata`, healthcheck `pg_isready`, sin puertos publicados), `app` (imagen GHCR, `env_file`, `depends_on: db: condition: service_healthy`), `caddy` (80/443, volúmenes `caddy_data`, `caddy_config`).
- `compose.override.yml` para desarrollo: build local, bind mount del código, PostgreSQL en `127.0.0.1:5433`, Flask debug, y `deploy/init-test-db.sql` montado en `/docker-entrypoint-initdb.d/` para crear `finance_test` en el primer arranque.
- Migraciones: `entrypoint.sh` ejecuta `alembic upgrade head` y luego `gunicorn --workers 1 --threads 8 --bind 0.0.0.0:8000 wsgi:app`. Una sola réplica: no hay carrera de migraciones.

## 15. Operación

- **Backup:** `deploy/backup.sh` ejecuta `pg_dump` comprimido a `/opt/finance/backups/`, retención 14 días; cron diario 03:15 `America/Lima`.
- **Restauración documentada:** `gunzip -c archivo.sql.gz | docker compose exec -T db psql -U finance finance`.
- **Rollback:** editar `APP_IMAGE` con el tag `sha-<anterior>`, `docker compose up -d app`.
- **Rotación de logs:** Docker `json-file` con `max-size: 10m`, `max-file: 3`; Caddy rota por tamaño.

## 16. Criterios de aceptación

1. Con el stack local levantado, se puede iniciar sesión, crear categorías, un budget mensual y movimientos de los tres tipos.
2. El budget muestra gastado/restante correctos y se actualiza al crear, editar o borrar un gasto, sin jobs ni recálculos manuales.
3. `transaction` no altera ingresos, gastos, balance ni budgets, pero aparece listada y sumada aparte como `debt_payments`.
4. Un gasto sin budget aparece como fila virtual de solo lectura, agrupada por categoría, sin romper el dashboard.
5. Rutas privadas redirigen a `/login`; POST sin CSRF se rechaza; el sexto intento fallido en 15 minutos responde 429 con `Retry-After`.
6. La navegación de mes por HTMX reemplaza el panel correcto sin recargar; un 409 por borrar categoría en uso muestra el toast.
7. La barra de budget se ve con la CSP de producción (sin `style` inline) y la consola no reporta violaciones de `script-src`.
8. `ruff check`, `ruff format --check`, `pytest` contra PostgreSQL, `alembic check` y `npm run css:build` pasan en CI.
9. Push a `main` publica la imagen en GHCR y actualiza el VPS; `https://finance.cristianjhl.com` responde con TLS válido y `/healthz` en 200.
10. Los logs salen en JSON con `request_id`, `status` y `duration_ms`; `docker compose logs app` es parseable línea a línea.

## 17. Fases de implementación

1. **Fundaciones:** repo hygiene (`.gitignore`, `.dockerignore`), `pyproject.toml`, `ruff`, `pre-commit`, `config.py`, `logging.py`, `extensions.py`, `shared` (`uuid7`, dinero, periodos, errores) y sus tests; `ci.yml` con lint/test/migrations.
2. **Dominio y UI:** categorías, budgets, movimientos, dashboard, auth, plantillas Jinja, HTMX, pipeline PostCSS y `app.js`; tests de servicios y rutas.
3. **Producción:** `Dockerfile` multi-stage, `compose` prod, `Caddyfile`, `entrypoint.sh`, GHCR, `deploy.yml`, backups y runbook del VPS.
