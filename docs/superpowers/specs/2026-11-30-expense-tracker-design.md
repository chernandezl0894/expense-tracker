# Expense Tracker — Diseño técnico

**Fecha:** 2026-11-30
**Estado:** aprobado para planificación (revisión 4, tres rondas de spec review incorporadas)
**Repo:** `github.com/chernandezl0894/expense-tracker` (público)
**Dominio:** `finance.cristhianjhl.com`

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
| Moneda | PEN fija en v1, `DECIMAL(14,2)`, formato `S/ 1,234.56` |
| Zona horaria | `America/Lima` por defecto para "mes actual" y "hoy"; fechas de negocio como `DATE` |
| Deploy | Docker Compose (app + PostgreSQL) + Nginx del host, imagen en GHCR |
| Runtime | Gunicorn, **1 worker con 8 threads**, detrás de Nginx |
| Logs | JSON a stdout con `structlog` + access log JSON de Nginx |
| Tests | `pytest` contra **PostgreSQL real**, misma versión que producción |
| CI/CD | Un solo workflow `.github/workflows/ci.yml` con deploy condicionado por `needs` |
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

- `routes` solo conoce HTTP: parsea formularios/query, llama a servicios, elige template o parcial y status code. **Una ruta puede componer varios servicios** para renderizar una página (por ejemplo, movimientos + dashboard + categorías); lo que no puede es hablar con un repositorio directamente.
- `service` ejecuta el caso de uso, valida reglas y **confirma la transacción**. Nunca recibe `request` y **nunca importa el service de otro módulo**. La existencia de una categoría se valida con la FK; los `IntegrityError` se traducen en errores de dominio (§7).
- `repository` encapsula consultas; no valida reglas ni hace `commit`.
- `dashboard` es de solo lectura y compone los repositorios de `movements` y `budgets`; no tiene repositorio propio ni duplica SQL.
- `shared` no importa módulos de dominio.

`create_app()` instancia servicios y el rate limiter una vez y los guarda en `app.extensions["services"]` y `app.extensions["login_rate_limiter"]`; las rutas los obtienen con `app/deps.py`.

```text
expense-tracker/
├─ .github/workflows/ci.yml
├─ app/
│  ├─ __init__.py          # create_app(), ProxyFix, blueprints, handlers, /healthz
│  ├─ config.py            # Settings desde env, fail-fast
│  ├─ deps.py              # acceso a servicios y limiter desde current_app
│  ├─ extensions.py        # db, csrf
│  ├─ logging.py           # structlog JSON + request_id
│  ├─ cli.py               # flask seed-categories
│  ├─ auth/                # routes.py, service.py, rate_limit.py
│  ├─ categories/          # models.py, repository.py, service.py, routes.py
│  ├─ budgets/             # ídem
│  ├─ movements/           # ídem
│  ├─ dashboard/           # routes.py, service.py
│  ├─ shared/              # ids.py, money.py, periods.py, errors.py, http.py
│  ├─ templates/           # base, páginas, partials, errors/
│  └─ static/
├─ assets/css/             # fuente PostCSS
├─ migrations/             # Alembic (env.py, versions/)
├─ tests/
├─ deploy/                 # nginx/, backup.sh, init-test-db.sql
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
CREATE INDEX ix_budgets_period ON budgets (period);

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
- `ix_budgets_period` sirve las consultas por mes, que el índice único `(category_id, period)` no cubre.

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

### Meses y fechas

Un mes `M` se representa por su primer día y se consulta como rango semiabierto `[M, M+1 mes)`. No se usa `LAST_DAY` ni comparaciones de string. El "mes actual" y "hoy" se calculan con `ZoneInfo(settings.timezone)` (`APP_TIMEZONE`, default `America/Lima`).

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
- **`BudgetRepository.status_for_period(period)` es el único dueño de las filas**: devuelve los budgets persistidos **y** las filas virtuales, ordenados por nombre de categoría. Las filas virtuales salen de una segunda consulta (categorías con `SUM(expense) > 0` y sin budget en ese mes) y se fusionan dentro del repositorio. Ni `BudgetService` ni `DashboardService` vuelven a concatenar.
- Fila virtual por categoría: `budget_id = NULL`, `amount = NULL`, `remaining = NULL`, `pct = NULL`, `is_virtual = true`, `over_budget = false`. Es de solo lectura, sin acciones de edición/borrado; la barra se reemplaza por `—` y el badge "Sin presupuesto".
- `pct` en filas persistidas: `int((spent / amount * 100).quantize(Decimal("1")))`, puede superar 100. `over_budget = remaining is not None and remaining < 0`.

### Dinero

- Se parsea desde string aceptando **exactamente un** separador decimal: `1234.56` o `1234,56`. Se rechazan los separadores de miles y los múltiples: `1,234.56`, `1.234.567`, `1,234,567`. Mensaje: "usa 1234.56".
- Se exige `Decimal > 0`, máximo 14 dígitos totales y 2 decimales; nunca `float`.
- Salida: `S/ 1,234.56` (PEN fija en v1).
- Los formularios de edición precargan el decimal crudo (`1234.56`), nunca el resultado de `format_money()` (`S/ 1,234.56`), para que el parser lo acepte.

### Categorías

- Nombre obligatorio, 1–80 caracteres, recortado. Unicidad case-insensitive vía índice sobre `lower(name)`.
- No se puede borrar una categoría con movimientos o budgets: el servicio captura el `23503`, hace `rollback()` y consulta `usage(id)` para lanzar un `ConflictError` con los conteos ("3 movimientos y 1 budget").
- Los tipos no restringen categorías: una categoría puede usarse para cualquier movimiento.
- La carrera entre dos altas con el mismo nombre se resuelve capturando `IntegrityError` SQLSTATE `23505` sobre `uq_categories_name_lower` y traduciéndola a `ConflictError`. En `delete`, un `23503` por `RESTRICT` también es `ConflictError` ("categoría en uso"), no un error de validación de campo.

### Validaciones de formulario

| Campo | Regla |
|---|---|
| `amount` | obligatorio, decimal > 0, ≤ 999,999,999,999.99 |
| `occurred_on` | obligatorio, `YYYY-MM-DD`, entre 2000-01-01 y "hoy" (en `APP_TIMEZONE`) + 1 año |
| `category_id` | UUID válido parseado en el servicio (malformado → `ValidationError`) y existente (FK `23503` → `ValidationError`); un `22P02` residual se mapea igual |
| `note` | opcional, ≤ 500, recortada, vacía → `None` |
| `period` | `YYYY-MM` en query o form; se guarda como día 1 |

## 7. Módulos e interfaces

### `shared`

```python
ids.uuid7(ts_ms: int | None = None) -> UUID
money.parse_amount(raw: str) -> Decimal
money.format_money(value: Decimal) -> str
periods.parse_month(raw: str) -> date
periods.month_range(day: date) -> tuple[date, date]
periods.current_month(tz: ZoneInfo) -> date
errors.DomainError(message: str, field: str | None = None)
errors.ValidationError / ConflictError / NotFoundError
errors.translate_integrity_error(exc: IntegrityError, *, context: str) -> DomainError

http.login_required(view)
http.is_htmx() -> bool
http.toast_response(html: str, message: str, level: str = "success", status: int = 200) -> Response
http.error_toast(message: str, status: int) -> Response
http.error_with_partial(main_html: str, message: str, status: int) -> Response
```

Contrato de respuestas:

- `toast_response`: éxito. Devuelve `html` como contenido principal y añade `HX-Trigger` con el toast.
- `error_toast`: errores sin contenido principal útil (CSRF, 500). Devuelve el toast como contenido principal y fuerza `HX-Retarget: #toast-root` + `HX-Reswap: innerHTML` + `X-Error-Fragment: 1`. El target original de la petición no se toca.
- `error_with_partial`: errores con parcial principal (409, 404). Devuelve el parcial afectado como contenido principal + toast OOB + `X-Error-Fragment: 1`, sin retarget, para que el target se reemplace.
- 422 no usa toast: devuelve el formulario con errores inline + `X-Error-Fragment: 1`.

`translate_integrity_error` lee `exc.orig.sqlstate` y el `context`:

| SQLSTATE | context | Resultado |
|---|---|---|
| `23503` | `movement`, `budget` | `ValidationError("category_id", "la categoría no existe")` |
| `23503` | `category_delete` | `ConflictError("la categoría está en uso")`; el servicio lo reemplaza con los conteos de `usage(id)` tras el rollback |
| `23505` | cualquiera | `ConflictError` con mensaje según el índice |
| `22P02` | `movement`, `budget` | `ValidationError("category_id", "identificador inválido")` |
| otro | cualquiera | se relanza |

**Todo servicio que capture `IntegrityError` ejecuta `db.session.rollback()` antes de lanzar el error de dominio**, para que el manejador pueda renderizar el formulario y consultar categorías sin una transacción abortada.

Los servicios parsean los UUID con `uuid.UUID(raw)` antes de tocar la base: un `category_id` malformado produce `ValidationError("category_id", "identificador inválido")` y nunca llega a PostgreSQL. El mapeo de `22P02` queda como red de seguridad para filtros u otras rutas.

**Semántica de no encontrado:** los repositorios `get(id)` devuelven `None`; los servicios `get`, `update` y `delete` lanzan `NotFoundError` cuando no existe. Las rutas traducen eso al contrato 404 de §8.

### `auth`

- `AuthService.authenticate(username, password) -> bool`: usuario con `hmac.compare_digest`, contraseña con `check_password_hash`.
- `LoginRateLimiter` (`auth/rate_limit.py`): `allow(ip) -> bool`, `record_failure(ip)`, `reset(ip)`, `clear()`. Ventana deslizante de 15 minutos con `dict[str, deque[float]]` y `threading.Lock`. 5 fallos permitidos; el **6.º intento** dentro de la ventana responde 429 con `Retry-After`. Un login exitoso llama `reset(ip)`.
- El limiter es un objeto único por app, en `app.extensions["login_rate_limiter"]`; los tests lo limpian en una fixture autouse.
- La IP real llega por `ProxyFix(x_for=1, x_proto=1, x_host=1)` porque solo Nginx puede alcanzar la app (§11).

### `categories`

```python
@dataclass(frozen=True)
class CategoryForm:
    name: str
```

- `CategoryService.list_all()`, `get(id)`, `create(CategoryForm)`, `rename(id, CategoryForm)`, `delete(id)`. Create y rename comparten `CategoryForm`.
- `CategoryRepository.list_all()`, `get(id)`, `get_by_name(name)`, `create(name)`, `rename(id, name)`, `delete(id)`, `usage(id) -> tuple[int, int]` (movimientos, budgets).
- `flask seed-categories` inserta de forma idempotente: Alimentación, Transporte, Vivienda, Servicios, Ocio, Salud, Educación, Salario, Tarjetas.

### `budgets`

```python
@dataclass(frozen=True)
class BudgetForm:
    category_id: str
    period: str
    amount: str

@dataclass(frozen=True)
class BudgetUpdateForm:
    amount: str

@dataclass(frozen=True)
class BudgetStatus:
    category_id: UUID
    category_name: str
    spent: Decimal
    budget_id: UUID | None
    amount: Decimal | None
    remaining: Decimal | None
    pct: int | None
    is_virtual: bool
    over_budget: bool
```

- `BudgetService.list_for_period(month) -> list[BudgetStatus]`, `get(id)`, `set(BudgetForm) -> tuple[BudgetStatus, bool]`, `update(id, BudgetUpdateForm)`, `delete(id)`.
- `BudgetRepository.status_for_period(period)` (persistidos + virtuales), `get(id)`, `upsert(category_id, period, amount) -> tuple[Budget, bool]`, `update(id, amount)`, `delete(id)`.
- `set()` hace upsert por `(category_id, period)`; el booleano indica si fue creación y el servicio emite `budget.created` o `budget.updated` según corresponda. `delete` solo aplica a filas persistidas.
- **`category_id` y `period` son inmutables al editar**: el formulario de edición los muestra como texto de solo lectura y `PUT /budgets/{id}` solo acepta `amount`. No existe ruta de conflicto por cambio de categoría/período; para mover un budget se borra y se crea otro.

### `movements`

```python
@dataclass(frozen=True)
class MovementForm:
    type: str
    amount: str
    occurred_on: str
    category_id: str
    note: str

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

- `MovementService.list(filters)`, `get(id)`, `create(MovementForm) -> Movement`, `update(id, MovementForm)`, `delete(id)`. El servicio parsea y valida el form (incluido `uuid.UUID(category_id)` y el `type` contra el enum); las rutas solo lo construyen con strings.
- `MovementFilters` se construye con valores ya parseados; un `category_id` inválido en el query de `/movements` se trata como filtro ausente y se registra un warning, sin 500.
- `MovementRepository.list(filters, limit: int = 200)` ordenado por `occurred_on DESC, created_at DESC`; `get(id)`, `create(...)`, `update(...)`, `delete(id)`, `totals(start, end) -> Totals`, `recent(limit) -> list[Movement]`.
- `recent(8)` devuelve los últimos 8 movimientos **globales** (sin filtro de fecha, incluye fechas futuras), con el mismo orden; el dashboard los etiqueta "Últimos movimientos".
- `MovementService.create/update/delete` valida, normaliza, traduce `IntegrityError`, hace `rollback()` si falla y confirma. Registra `movement.created|updated|deleted` con `movement_id` y `type`.

### `dashboard`

- `DashboardService.cards(month) -> Totals` usa `MovementRepository.totals()`.
- `DashboardService.summary(month) -> MonthSummary` combina `cards(month)`, `BudgetRepository.status_for_period()` y `MovementRepository.recent(8)`.
- `MonthSummary`: `income`, `expense`, `balance`, `debt_payments`, `budgets: list[BudgetStatus]`, `recent: list[Movement]`.

## 8. Rutas y contrato HTMX

| Método | Ruta | Respuesta |
|---|---|---|
| GET | `/login` | página completa |
| POST | `/login` | redirect 303 a `/` o 422/429 con la página de login |
| POST | `/logout` | redirect 303 a `/login` |
| GET | `/` | página completa del dashboard, `?month=YYYY-MM` |
| GET | `/movements` | página completa, filtros `month`, `type`, `category_id` |
| GET | `/movements/new` | parcial `movement-form` vacío (reset) |
| GET | `/movements/{id}/edit` | parcial `movement-form` precargado |
| POST | `/movements` | éxito: form vacío + OOB `movements-panel` + OOB `summary-cards` |
| PUT | `/movements/{id}` | igual que POST |
| DELETE | `/movements/{id}` | parcial `movements-panel` + OOB `summary-cards` |
| GET | `/budgets` | página completa, `?month=YYYY-MM` |
| GET | `/budgets/new` | parcial `budget-form` vacío |
| GET | `/budgets/{id}/edit` | parcial `budget-form` precargado |
| POST | `/budgets` | form vacío + OOB `budget-table` |
| PUT | `/budgets/{id}` | igual que POST |
| DELETE | `/budgets/{id}` | parcial `budget-table` |
| GET | `/categories` | página completa |
| GET | `/categories/new` | parcial `category-form` vacío |
| GET | `/categories/{id}/edit` | parcial `category-form` precargado |
| POST | `/categories` | form vacío + OOB `category-list` |
| PUT | `/categories/{id}` | igual que POST |
| DELETE | `/categories/{id}` | parcial `category-list` |
| GET | `/healthz` | `{"status":"ok","db":"ok"}` o 503 |

Sin `month`, `/`, `/movements` y `/budgets` usan el mes actual en `APP_TIMEZONE`. Un `month` inválido en una petición HTMX responde `HX-Redirect` a la misma ruta con el mes actual; sin HTMX responde 400 con página de error. `/login` y `/healthz` son las únicas rutas exentas de `login_required`.

### Estado de vista en mutaciones

Las respuestas de mutación re-renderizan el panel y las tarjetas, así que necesitan el mes y los filtros que se estaban viendo. Se transportan en campos ocultos y `hx-vals`, **con nombres propios** para no chocar con los campos del movimiento:

| Página | Filtros de URL | Estado oculto en formularios/botones |
|---|---|---|
| Movimientos | `month`, `type`, `category_id` | `view_month`, `view_type`, `view_category_id` |
| Budgets | `month` | `view_month` |
| Categorías | — | — |

- Las rutas de mutación leen `view_*` con `request.values`; si faltan o son inválidos, usan el mes actual y sin filtros.
- Las tarjetas OOB se generan con `DashboardService.cards(view_month)`; el panel con `MovementService.list(MovementFilters(view_month, view_type, view_category_id))`.
- `GET /movements/new` y `/{id}/edit` reciben `view_*` por query y los devuelven como campos ocultos; "Cancelar" apunta a `/movements/new` con los mismos valores.
- `GET /budgets/new?month=YYYY-MM` precarga el período y conserva `view_month`; "Cancelar" apunta a `/budgets/new?month=<view_month>`.
- Los botones de borrado envían `hx-vals` con los `view_*` correspondientes.

### Navegación y filtros (GET)

Las páginas siempre devuelven el documento completo (URLs compartibles). La navegación HTMX reemplaza un **wrapper que incluye las tarjetas y el panel**, para que los totales no queden del mes anterior:

```html
<select name="month"
        hx-get="/movements"
        hx-target="#movements-content"
        hx-select="#movements-content"
        hx-swap="outerHTML"
        hx-include="#movements-filters"
        hx-push-url="true">
```

`hx-include` conserva `type` y `category_id` al cambiar de mes; si se prefiere reiniciar filtros, se documenta explícitamente en la UI.

- `/` usa `#dashboard-content` (tarjetas + budgets + recientes).
- `/movements` usa `#movements-content` (tarjetas + slot de formulario + panel).
- `/budgets` usa `#budgets-content` (slot de formulario + tabla).

### Formularios y swaps

Cada página renderiza un slot con un formulario (vacío por defecto). `/new` **es** el endpoint de reset/forma vacía: no existe una ruta separada de cierre.

| Módulo | Slot | Crear/editar | Swap |
|---|---|---|---|
| Movimientos | `#movement-form-slot` | POST `/movements`, PUT `/movements/{id}` | `innerHTML` sobre el slot; respuesta con raíz `#movement-form` |
| Budgets | `#budget-form-slot` | POST `/budgets`, PUT `/budgets/{id}` | `innerHTML` sobre el slot; raíz `#budget-form` |
| Categorías | `#category-form-slot` | POST `/categories`, PUT `/categories/{id}` | `innerHTML` sobre el slot; raíz `#category-form` |

- `new`/`edit` usan `hx-target` al slot con `hx-swap="innerHTML"`.
- Borrar usa `hx-delete` con `hx-target` al panel/tabla/lista y **`hx-swap="outerHTML"`**; el parcial de respuesta tiene la misma raíz (`#movements-panel`, `#budget-table`, `#category-list`), sin IDs duplicados.
- **OOB de datos** (panel, tarjetas, tabla, lista) solo viaja en respuestas exitosas. El formulario no se actualiza por OOB: es el contenido principal que se cambia en el slot. Los errores pueden llevar **únicamente** el OOB de toast. El parcial principal de un error siempre corresponde al target de la petición: formulario para create/update, listado/panel para delete (§Errores).
- Los selects de `month`, `type` y `category_id` usan `hx-get` a la ruta de la página, `hx-target`/`hx-select` al wrapper, `hx-include="#movements-filters"`, `hx-trigger="change"` y `hx-push-url="true"`.
- `#toast-root` vive directamente bajo `<body>`, fuera de todos los wrappers y paneles, para que un OOB de toast no se pierda cuando el target principal se reemplaza.

### Respuestas sin HTMX

- Los formularios de creación sin HTMX (POST) responden **303** a la URL de la página con el estado de vista en query; un 422 renderiza la página completa con errores en el formulario.
- Un `<form>` HTML no puede emitir PUT/DELETE: la edición y el borrado son HTMX-only. Una petición directa PUT/DELETE (curl, tests) responde **303** tras el éxito; no se ofrece fallback clásico para editar.
- Las rutas de página sin HTMX devuelven documento completo; los errores devuelven `errors/400.html`, `404.html`, `409.html` o `500.html`.

### Errores

El contenido principal de una respuesta de error debe ser el parcial que el target de la petición espera. Si no, se usa `error_toast` con retarget a `#toast-root`.

| Petición | 422 | 409 | 404 |
|---|---|---|---|
| Create/update (target = form slot) | `#...-form` con errores por campo | `#...-form` con banner y valores preservados | `error_toast` (target y formulario intactos) |
| Delete (target = panel/tabla/lista) | no aplica | panel/tabla/lista + toast OOB | panel/tabla/lista + toast OOB |
| Página GET | — | página 409 | página 404 |

| Error genérico | Status | Sin HTMX | Con HTMX |
|---|---|---|---|
| `CSRFError` | 400 | página 400 | `error_toast` (retarget a `#toast-root`) |
| Rate limit login | 429 | página de login con mensaje y `Retry-After` | no aplica (login es full page) |
| Excepción no controlada | 500 | `errors/500.html` con `request_id` | `error_toast` genérico (retarget a `#toast-root`) |

- Todas las respuestas HTMX de error añaden `X-Error-Fragment: 1`.
- `error_with_partial(main_html, message, status)` recibe el parcial que coincide con el target; el llamador decide si es formulario o listado.

`app.js` escucha `htmx:beforeSwap` y permite el swap de respuestas de error solo cuando existe `X-Error-Fragment` y el status está en `{400, 404, 409, 422, 500}`. Los casos de `error_toast` reemplazan únicamente `#toast-root` (más los OOB indicados) y dejan intacto el target original.

- Sin sesión: `login_required` redirige a `/login`; si es HTMX, responde `HX-Redirect`.
- IDs estables: `dashboard-content`, `summary-cards`, `movements-content`, `movement-form-slot`, `movement-form`, `movements-panel`, `budgets-content`, `budget-form-slot`, `budget-form`, `budget-table`, `category-form-slot`, `category-form`, `category-list`, `toast-root`.
- Todas las páginas base incluyen `#toast-root`; los parciales de error OOB dependen de ese target y hay tests que lo verifican.

## 9. UI y pipeline CSS

Tema oscuro, acento verde, sin frameworks CSS.

- Layout: `main` con `width: min(100% - 2rem, 72rem)`, grid fluido; en móvil la navegación colapsa a barra superior. Sin anchos fijos en px para contenido.
- Tokens en `assets/css/tokens.css`: fondos (`#0b0f0e`, `#121917`, `#1a2420`), texto (`#e6f2ec`), muted, `--primary: #22c55e`, `--primary-strong: #16a34a`, danger, warning, radios, sombras, escala de espaciado con `clamp()`.
- Componentes: tarjetas de resumen, tabla responsive, barra de budget, badges (ingreso/gasto/deuda/excedido/sin presupuesto), formularios con foco visible, toast, botones primario/secundario/peligro.
- **Barra de budget con `<progress value="{spent}" max="{amount}">`** cuando `amount` existe, estilada con `accent-color` y pseudo-elementos. Sin `amount` (fila virtual) se muestra `—` y el badge "Sin presupuesto". No se usan `style="width: …"` inline. Clase `is-over` cuando `over_budget`.
- Accesibilidad: contraste AA, `:focus-visible`, labels asociados, `aria-live="polite"` en `#toast-root`, HTML semántico, `<progress>` con `aria-label`.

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
- HTMX 2 se carga desde `unpkg.com` con versión fijada e `integrity` verificado; no hay JavaScript inline. `app.js` (externo) configura toasts, `htmx:beforeSwap` y el comportamiento de los formularios.

## 10. Configuración

`app/config.py` expone `Settings.from_env()` y falla al arrancar si falta una variable obligatoria, listando todas las faltantes.

| Variable | Obligatoria | Default | Uso |
|---|---|---|---|
| `SECRET_KEY` | sí | — | firma de sesión y CSRF |
| `DATABASE_URL` | sí | — | `postgresql+psycopg://...` para ejecutar Flask fuera de Compose |
| `APP_USERNAME` | sí | — | usuario único |
| `APP_PASSWORD_HASH` | sí | — | hash de `werkzeug.security` |
| `APP_TIMEZONE` | no | `America/Lima` | mes actual y "hoy" |
| `LOG_LEVEL` | no | `INFO` | structlog |
| `SESSION_COOKIE_SECURE` | no | `true` | false solo en local |
| `POSTGRES_USER` | compose | `finance` | credencial de la base |
| `POSTGRES_PASSWORD` | compose | — | credencial de la base |
| `POSTGRES_DB` | compose | `finance` | nombre de la base |
| `APP_IMAGE` | deploy | — | tag de imagen en compose |
| `TEST_DATABASE_URL` | tests | — | base `finance_test` |

Compose construye la URL interna y **siempre** sobrescribe la del host:

```yaml
db:
  environment:
    POSTGRES_USER: ${POSTGRES_USER}
    POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    POSTGRES_DB: ${POSTGRES_DB}
app:
  environment:
    DATABASE_URL: postgresql+psycopg://${POSTGRES_USER}:${POSTGRES_PASSWORD}@db:5432/${POSTGRES_DB}
```

`POSTGRES_PASSWORD` debe ser alfanumérico (32 caracteres) para no necesitar URL-encoding. `.env.example` documenta ambas rutas: `DATABASE_URL` apuntando a `localhost:5433` para correr Flask directo, `POSTGRES_*` para Compose y `SESSION_COOKIE_SECURE=false` para HTTP local. `.env` está en `.gitignore` desde el primer commit. El hash se genera con `python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('TU_CLAVE'))"`.

`tzdata` (PyPI) está en las dependencias de runtime para que `ZoneInfo("America/Lima")` funcione en `python:3.13-slim`.

## 11. Seguridad

- Cookie de sesión `HttpOnly`, `Secure` (configurable en local), `SameSite=Lax`, expiración 14 días.
- CSRF global con Flask-WTF en POST/PUT/DELETE; token en header `X-CSRFToken` vía `hx-headers` y campo oculto en formularios.
- Contraseña solo como hash scrypt de Werkzeug; nunca se loguea ni se devuelve.
- Rate limit de login determinista: 1 worker, contador en memoria, 5 fallos/15 min por IP real; el 6.º intento responde 429. Reinicio del contenedor limpia contadores (documentado y aceptable para uso personal).
- `ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)`: Nginx es el único origen posible de la app, así que confiar en un salto es seguro. Sin esto, todas las IPs serían la del proxy.
- Nginx del host (ya operativo con otros sitios) añade un `server` block para `finance.cristhianjhl.com`; no se detiene ni se modifica ningún site existente. TLS con `certbot --nginx` y renovación por el timer del sistema.
- Headers en el server 443 de Nginx, vía `deploy/nginx/security-headers.conf`: `Strict-Transport-Security`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`, CSP:
  `default-src 'self'; script-src 'self' https://unpkg.com; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`.
  `style-src 'unsafe-inline'` es una excepción deliberada: htmx inyecta un `<style>` para sus indicadores y no hay estilos controlados por el usuario; `script-src` permanece estricto y el CSS de la app es externo.
- Nginx publica 80/443 en el host. La app se publica solo en `127.0.0.1:8000` y PostgreSQL no publica puertos: ambos quedan fuera del alcance de internet.
- Contenedor de la app como usuario no-root (uid 10001) y sin shell de sistema.
- `debug=False` en producción; `SECRET_KEY` de producción distinto del local.

## 12. Observabilidad

- `structlog` con `merge_contextvars`, `add_log_level`, `TimeStamper(iso, utc)`, `JSONRenderer` y `ProcessorFormatter` para capturar también logs de Flask/Werkzeug/Gunicorn.
- Middleware por request: genera o propaga `X-Request-ID`, enlaza `request_id`, `http.method`, `http.path`, y al terminar emite `http.request` con `status` y `duration_ms`. Status ≥ 500 en nivel `error`.
- Eventos de dominio: `movement.created|updated|deleted`, `budget.created|updated|deleted`, `category.created|renamed|deleted`, `auth.login_succeeded|login_failed|rate_limited`.
- Nunca se loguean contraseñas, hashes ni el cuerpo completo del formulario.
- Nginx escribe access log JSON en `/var/log/nginx/finance.access.log` usando un `log_format` en `/etc/nginx/conf.d/00-json-log.conf`; la rotación la hace `logrotate` del sistema.
- Los logs de la app van a stdout y los recoge Docker con `json-file` (tamaño y archivos limitados).
- `/healthz` ejecuta `SELECT 1` con timeout corto y responde 200/503; lo usan el healthcheck de Compose y el job de deploy.

## 13. Pruebas

`pytest` + `pytest-cov` **contra PostgreSQL 17**, el mismo motor de producción. No se usa SQLite: así se validan UUID nativos, `NUMERIC` exacto, FKs `RESTRICT`, CHECKs y el índice funcional `lower(name)`.

- `TEST_DATABASE_URL` apunta a `finance_test` (local: contenedor `db`; CI: servicio de PostgreSQL con esa variable explícita).
- Una fixture de sesión ejecuta `Base.metadata.create_all`.
- Aislamiento: antes de cada test `TRUNCATE movements, budgets, categories CASCADE` y, en una fixture autouse, `login_rate_limiter.clear()`.
- Migraciones: en CI se corre `alembic upgrade head`, `alembic check` (sin drift entre modelos y migraciones) y `alembic downgrade base` sobre una base vacía.
- CI usa `pytest --cov=app --cov-fail-under=80` y `SESSION_COOKIE_SECURE=false` (el test client usa HTTP).

Casos mínimos:

1. `uuid7`: versión 7, variante RFC 4122, orden estricto con `ts_ms` inyectado.
2. `parse_amount`: coma, punto, ambos separadores, separadores repetidos, cero, negativos, > 2 decimales, no numérico.
3. `parse_month`/`month_range`: diciembre → enero, mes inválido.
4. `Settings.from_env`: fail-fast con la lista de variables faltantes; `SESSION_COOKIE_SECURE` respetado.
5. Categorías: duplicado case-insensitive (incluye el índice `lower`), `IntegrityError` 23505 traducido, rename, borrado bloqueado con uso, `rollback()` tras el 23503 y mensaje con los conteos de `usage(id)`.
6. Budgets: upsert idempotente con `created` correcto; `spent` con gastos del mes; exclusión de ingresos/transactions; gastos de otro mes; excedido negativo; fila virtual por categoría con `over_budget=False` y `pct=None`.
7. Movimientos: crear/editar/borrar actualiza totales; validaciones de monto, fecha, `category_id` malformado → 422 y categoría inexistente (FK + rollback), y nota; orden del listado.
8. Dashboard: ingresos, gastos, `balance = income - expense`, `debt_payments` informativo, fila sin presupuesto y "últimos movimientos" globales.
9. Auth: login correcto/incorrecto, redirect sin sesión, CSRF ausente → 400, 5 fallos y **6.º → 429**, login exitoso limpia el limiter.
10. Rutas HTMX: 422 deja el panel intacto y muestra errores en el slot (movimientos, budgets y categorías); 409 al borrar categoría en uso con toast y lista intacta; 409 al crear/renombrar categoría duplicada devuelve el formulario con banner y no el listado; 404 en edit/update devuelve toast y deja el target intacto; 404 en delete devuelve el panel/lista + toast; éxito con `HX-Trigger`; GET de página devuelve documento completo con el wrapper seleccionable; CSRF y 500 HTMX no vacían el target (retarget al toast).
11. Navegación de mes: cambiar mes actualiza tabla **y** tarjetas en la misma respuesta y conserva `type`/`category_id`; mes inválido → `HX-Redirect` en HTMX y 400 sin HTMX; mes ausente → mes actual en `APP_TIMEZONE`.
12. Mutaciones con `view_*`: crear un movimiento viendo un mes pasado devuelve panel y tarjetas de ese mes; borrar con filtros conserva el filtro.
13. Render: `/` y `/movements` incluyen `#summary-cards`; todas las páginas base incluyen `#toast-root` fuera de los wrappers; ninguna plantilla renderizada contiene `style=` ni `<script>` inline.
14. `/healthz` 200 con base disponible y 503 si falla la conexión.
15. CRUD de rutas para categorías, budgets y movimientos, incluyendo redirección 303 sin HTMX.
16. Las páginas no contienen `style=` inline (barra de budget con `<progress>`) y `script-src` solo permite `self` y `unpkg.com`; la comprobación de consola del navegador queda como UAT manual.

Cobertura objetivo: ≥ 80% en `app/` (sin templates), verificada con `--cov-fail-under=80`.

## 14. CI/CD y despliegue

Un único workflow `.github/workflows/ci.yml` (push y pull_request) con jobs encadenados; el deploy vive en el mismo workflow y depende de todos los checks, así que siempre publica el SHA que pasó CI.

| Job | Qué hace |
|---|---|
| `lint` | Python 3.13, `pip install -e ".[dev]"`, `ruff check .`, `ruff format --check .` |
| `test` | PostgreSQL 17, `TEST_DATABASE_URL=postgresql+psycopg://finance:finance@localhost:5432/finance_test`, `SESSION_COOKIE_SECURE=false`, `SECRET_KEY=test-secret`, `APP_USERNAME=test`, `APP_PASSWORD_HASH=scrypt:32768:8:1$lkkcawF69INetzYk$e01db722c8e6e5ad3094b46ae64a9f3045c00b64f5a96ed9d43a7ca8db3bc8fcb9dae5ba3309ed2e7eac0aaac0d5d5c540e56cdc073d7e3a94f4b0b28fbb0018` (hash de `test`, solo CI), `pytest --cov=app --cov-fail-under=80` |
| `migrations` | PostgreSQL 17, `DATABASE_URL=postgresql+psycopg://finance:finance@localhost:5432/finance`, `alembic upgrade head`, `alembic check`, `alembic downgrade base` |
| `css` | Node 22, `npm ci`, `npm run css:build` |
| `docker` | PR: `docker build` sin push. `main`: buildx + push a GHCR `sha-<sha>` y `latest` |
| `deploy` | `needs: [lint, test, migrations, css, docker]`, solo en push a `main` |

Detalles de `deploy`:

- `if: github.event_name == 'push' && github.ref == 'refs/heads/main'`, `environment: production`, `concurrency: deploy-production` con `cancel-in-progress: false`.
- Permisos `contents: read`, `packages: write`; login a GHCR con `GITHUB_TOKEN`.
- Build y push de `ghcr.io/chernandezl0894/expense-tracker:sha-<sha>` en el job `docker`; `deploy` reutiliza exactamente ese tag (mismo `github.sha`).
- SSH al VPS con `VPS_SSH_KEY`, actualiza `APP_IMAGE` en `/opt/finance/.env`, `docker compose pull app`, `docker compose up -d --remove-orphans`, `docker image prune -f`.
- Espera hasta 90 s a `https://finance.cristhianjhl.com/healthz`; si no responde 200, el job falla y queda el tag anterior para rollback.
- Concurrency del workflow: `group: ci-${{ github.ref }}` y `cancel-in-progress: ${{ github.event_name == 'pull_request' }}`.

Secrets: `VPS_HOST`, `VPS_USER`, `VPS_SSH_KEY`, `VPS_PORT` (opcional), `VPS_PATH` (default `/opt/finance`).

### VPS

- Ubuntu con Docker Engine + Compose plugin; usuario `deploy` en el grupo `docker` (`usermod -aG docker deploy`) y clave SSH dedicada sin passphrase.
- `/opt/finance/`: `docker-compose.yml`, `.env`, `backups/`.
- `docker login ghcr.io` con PAT `read:packages` guardado en `~/.docker/config.json` del usuario `deploy`.
- DNS: `A finance → 181.215.135.9` (o la IP vigente); el certificado se emite con `certbot --nginx -d finance.cristhianjhl.com`.
- **Nginx del host:** ya sirve `afrodita-joyeria.com`, `ec-shop.store`, `vault.cristianjhl.com` y `yookie.pe`. Se añade un site nuevo sin tocar los existentes:
  - `deploy/nginx/finance.cristhianjhl.com.conf` → `/etc/nginx/sites-available/`, symlink en `sites-enabled/`.
  - `deploy/nginx/00-json-log.conf` → `/etc/nginx/conf.d/`, con un `log_format finance_json` (nombre único para no colisionar con los sites existentes).
  - `deploy/nginx/security-headers.conf` → `/etc/nginx/snippets/finance-security-headers.conf`, incluido solo en el server 443.
  - El server block declara `access_log /var/log/nginx/finance.access.log finance_json;` (además de `error_log` propio) para que el log JSON de §12 quede realmente activo.
  - Flujo: `nginx -t`, `systemctl reload nginx`, `certbot --nginx -d finance.cristhianjhl.com`. Certbot crea el 443 y el redirect desde 80; después se añade el snippet de headers.
  - El archivo del repo es la plantilla inicial. Tras emitir el certificado, la copia del servidor la gestiona certbot; no se recopia la plantilla encima sin revisar el diff.
  - `proxy_pass http://127.0.0.1:8000;` con `Host`, `X-Real-IP`, `X-Forwarded-For`, `X-Forwarded-Proto` y `client_max_body_size 2m`.
- Compose: `db` (postgres:17-alpine, variables `POSTGRES_*`, volumen `pgdata`, healthcheck `pg_isready`, sin puertos publicados) y `app` (imagen GHCR, `env_file`, `DATABASE_URL` construida por Compose, `depends_on: db: condition: service_healthy`, `ports: ["127.0.0.1:8000:8000"]`, healthcheck contra `http://127.0.0.1:8000/healthz`). No hay contenedor de proxy.
- `compose.override.yml` para desarrollo: build local, bind mount del código, PostgreSQL en `127.0.0.1:5433`, Flask debug, `SESSION_COOKIE_SECURE=false`, y `deploy/init-test-db.sql` montado en `/docker-entrypoint-initdb.d/` para crear `finance_test` en el primer arranque.
- Migraciones: `entrypoint.sh` ejecuta `alembic upgrade head` y luego `gunicorn --workers 1 --threads 8 --bind 0.0.0.0:8000 wsgi:app`. Una sola réplica: no hay carrera de migraciones.
- El workflow de deploy **no** toca Nginx ni certbot: solo actualiza la imagen y el contenedor. Los cambios de Nginx son manuales y pasan por `nginx -t` antes de recargar.

## 15. Operación

- **Backup:** `deploy/backup.sh` ejecuta `pg_dump` comprimido a `/opt/finance/backups/`, retención 14 días; cron diario 03:15 con `CRON_TZ=America/Lima` en el crontab (o el TZ del host, que ya es `America/Lima`).
- **Restauración:** `gunzip -c archivo.sql.gz | docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB"'` (las variables las inyecta Compose en el contenedor).
- **Rollback de imagen:** editar `APP_IMAGE` con el tag `sha-<anterior>`, `docker compose up -d app`. Las migraciones deben ser aditivas y retrocompatibles: revertir la imagen **no** revierte el esquema. El rollback por health check fallido es manual; si la migración fue destructiva, se restaura el backup previo antes de arrancar la versión anterior.
- **Rotación de logs:** Docker `json-file` con `max-size: 10m`, `max-file: 3`; `logrotate` del sistema rota los access logs de Nginx.

## 16. Criterios de aceptación

1. Con el stack local levantado, se puede iniciar sesión, crear categorías, un budget mensual y movimientos de los tres tipos.
2. El budget muestra gastado/restante correctos y se actualiza al crear, editar o borrar un gasto, sin jobs ni recálculos manuales.
3. `transaction` no altera ingresos, gastos, balance ni budgets, pero aparece listada y sumada aparte como `debt_payments`.
4. Un gasto sin budget aparece como fila virtual de solo lectura, con `—` y badge "Sin presupuesto", sin romper el dashboard.
5. Rutas privadas redirigen a `/login`; POST sin CSRF se rechaza; el sexto intento fallido en 15 minutos responde 429 con `Retry-After`.
6. La navegación de mes por HTMX actualiza tabla y tarjetas en la misma respuesta; un 409 por borrar categoría en uso muestra el toast y deja la lista intacta.
7. Un POST inválido muestra los errores en el formulario y no reemplaza el listado; un error de CSRF o 500 no vacía el target.
8. Crear o borrar un movimiento mientras se ve un mes pasado conserva ese mes y sus filtros en la respuesta.
9. Las plantillas renderizadas no contienen `style=` ni `<script>` inline y la barra de budget usa `<progress>`; la comprobación manual de la consola del navegador no muestra violaciones de `script-src`.
10. `ruff check`, `ruff format --check`, `pytest` contra PostgreSQL, `alembic check` y `npm run css:build` pasan en CI.
11. Push a `main` publica la imagen en GHCR con el SHA validado y actualiza el VPS; `https://finance.cristhianjhl.com` responde con TLS válido y `/healthz` en 200.
12. Los logs salen en JSON con `request_id`, `status` y `duration_ms`; `docker compose logs app` es parseable línea a línea.

## 17. Fases de implementación

Cada fase termina en un estado verificable y tiene su propio plan:

1. **Fundaciones (sin dominio):** repo hygiene (`.gitignore`, `.dockerignore`), `pyproject.toml`, `ruff`, `pre-commit`, `config.py`, `logging.py`, `extensions.py`, `shared` (`uuid7`, dinero, periodos, errores) y sus tests; `ci.yml` con `lint` y `test` únicamente.
2. **Datos y categorías/budgets:** scaffold de Alembic (`alembic.ini`, `migrations/env.py`, baseline con las tablas `categories`, `budgets` y `movements`), **modelos de las tres tablas** (el modelo `Movement` es solo metadata en esta fase), repositorios y servicios de categorías y budgets, comandos CLI; se añade el job `migrations` a CI. Las filas virtuales se prueban insertando movimientos con SQL directo; el repositorio y servicio de movimientos llegan en la fase 3.
3. **Movimientos y dashboard:** repositorios y servicios de movimientos y dashboard, `Totals`, filtros y tests de dominio.
4. **Web:** `deps.py`, auth + limiter, rutas, plantillas, HTMX, `app.js`, pipeline PostCSS, tests de rutas y de render; se añade el job `css` a CI.
5. **Producción:** `Dockerfile` multi-stage, compose prod, site de Nginx + certbot, `entrypoint.sh`, GHCR, jobs `docker` y `deploy`, backups y runbook del VPS.
