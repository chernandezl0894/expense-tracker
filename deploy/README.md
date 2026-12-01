# Runbook de despliegue — finance.cristhianjhl.com

Este documento asume que ya existen en GitHub los secrets `VPS_HOST`,
`VPS_USER`, `VPS_PATH` y `VPS_SSH_KEY`, y que el VPS tiene Docker, DNS
apuntando a `181.215.135.9` y el grupo `docker` configurado.

## 1. Preparar `/opt/finance`

En el VPS, como `deploy`:

```bash
sudo mkdir -p /opt/finance/backups
sudo chown -R deploy:deploy /opt/finance
```

Desde tu máquina local, copia el compose:

```bash
scp docker-compose.yml deploy@181.215.135.9:/opt/finance/
```

> No copies `docker-compose.override.yml` al VPS: ese archivo es solo para
> desarrollo local (expone Postgres en 5433 y crea `finance_test`).

## 2. Crear el `.env` de producción

Genera los valores en tu máquina:

```bash
openssl rand -hex 32          # SECRET_KEY
openssl rand -hex 16          # POSTGRES_PASSWORD (32 caracteres alfanuméricos)
```

Genera el hash de tu contraseña de acceso (en el venv local):

```bash
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('TU_CLAVE'))"
```

En el VPS crea `/opt/finance/.env`:

```bash
nano /opt/finance/.env
chmod 600 /opt/finance/.env
```

Contenido (el hash va entre comillas simples porque contiene `$`):

```dotenv
SECRET_KEY=PEGA_EL_HEX_DE_64
APP_USERNAME=cristhian
APP_PASSWORD_HASH='PEGA_EL_HASH'
APP_TIMEZONE=America/Lima
LOG_LEVEL=INFO
SESSION_COOKIE_SECURE=true

POSTGRES_USER=finance
POSTGRES_PASSWORD=PEGA_EL_HEX_DE_32
POSTGRES_DB=finance

APP_IMAGE=ghcr.io/chernandezl0894/expense-tracker:latest
```

## 3. Login de Docker contra GHCR

Crea un PAT clásico con scope `read:packages` (o uno fine-grained con
`Packages: read`). En el VPS:

```bash
echo "TU_PAT" | docker login ghcr.io -u chernandezl0894 --password-stdin
```

Comprueba:

```bash
docker pull ghcr.io/chernandezl0894/expense-tracker:latest
```

Si el paquete aún no existe, el primer push a `main` lo crea; puedes saltarte
este pull y volver después del primer build.

## 4. Nginx y certificado

Copia los archivos desde el repo local:

```bash
scp deploy/nginx/00-json-log.conf deploy@181.215.135.9:/tmp/
scp deploy/nginx/finance.cristhianjhl.com.conf deploy@181.215.135.9:/tmp/
scp deploy/nginx/security-headers.conf deploy@181.215.135.9:/tmp/
```

En el VPS:

```bash
sudo cp /tmp/00-json-log.conf /etc/nginx/conf.d/00-json-log.conf
sudo cp /tmp/finance.cristhianjhl.com.conf /etc/nginx/sites-available/finance.cristhianjhl.com
sudo ln -s /etc/nginx/sites-available/finance.cristhianjhl.com /etc/nginx/sites-enabled/finance.cristhianjhl.com
sudo mkdir -p /etc/nginx/snippets
sudo cp /tmp/security-headers.conf /etc/nginx/snippets/finance-security-headers.conf
sudo nginx -t
sudo systemctl reload nginx
```

Emite el certificado:

```bash
sudo certbot --nginx -d finance.cristhianjhl.com
```

Certbot añade el `listen 443 ssl` y el redirect desde HTTP. Después edita el
server block 443 y añade:

```nginx
include /etc/nginx/snippets/finance-security-headers.conf;
```

Valida y recarga:

```bash
sudo nginx -t
sudo systemctl reload nginx
```

> No sobrescribas después `sites-available/finance.cristhianjhl.com` con la
> plantilla del repo: certbot ya lo gestiona. Si necesitas cambiar algo, edita
> la copia del servidor y revisa el diff.

## 5. Primer despliegue

El workflow solo despliega si existe la variable de repositorio
`DEPLOY_ENABLED`. Actívala cuando los pasos anteriores estén listos:

```bash
gh variable set DEPLOY_ENABLED --body "true"
```

Luego:

```bash
git push origin main
```

o, para no hacer un commit vacío:

```bash
gh workflow run ci.yml --ref main
```

El job `deploy`:

1. Copia `docker-compose.yml` al VPS.
2. Actualiza `APP_IMAGE` en `/opt/finance/.env` con el tag `sha-<commit>`.
3. Hace `docker compose pull app` y `docker compose up -d --remove-orphans`.
4. Espera hasta 90 s a `https://finance.cristhianjhl.com/healthz`.

También puedes hacer el primer arranque a mano:

```bash
cd /opt/finance
docker compose pull app
docker compose up -d
docker compose logs -f app
```

## 6. Verificación

```bash
curl -fsS https://finance.cristhianjhl.com/healthz
docker compose ps
docker compose logs --tail=50 app
```

Debe responder:

```json
{"db":"ok","status":"ok"}
```

Y la app debe abrir el login en `https://finance.cristhianjhl.com`.

## 7. Backup diario

Copia el script y hazlo ejecutable:

```bash
scp deploy/backup.sh deploy@181.215.135.9:/opt/finance/backup.sh
ssh deploy@181.215.135.9 'chmod +x /opt/finance/backup.sh'
```

Pruébalo:

```bash
/opt/finance/backup.sh
ls -lh /opt/finance/backups/
```

Cron del usuario `deploy`:

```bash
crontab -e
```

```cron
CRON_TZ=America/Lima
15 3 * * * /opt/finance/backup.sh >> /opt/finance/backups/backup.log 2>&1
```

Retención: 14 días, aplicada por el propio script.

Restauración:

```bash
gunzip -c /opt/finance/backups/finance-YYYYMMDD-HHMMSS.sql.gz \
  | docker compose exec -T db sh -c 'psql -U "$POSTGRES_USER" "$POSTGRES_DB"'
```

## 8. Rollback

Cada deploy usa un tag `sha-<commit>`. Para volver a uno anterior:

```bash
cd /opt/finance
sed -i 's|^APP_IMAGE=.*|APP_IMAGE=ghcr.io/chernandezl0894/expense-tracker:sha-COMMIT_ANTERIOR|' .env
docker compose pull app
docker compose up -d app
```

Las migraciones deben ser aditivas/retrocompatibles. Revertir la imagen no
revierte el esquema; si una migración fue destructiva, restaura el backup antes
de arrancar la versión anterior.

## 9. Logs y diagnóstico

```bash
docker compose logs -f app
docker compose logs -f db
sudo tail -f /var/log/nginx/finance.access.log
sudo tail -f /var/log/nginx/finance.error.log
```

Los logs de la app son JSON con `request_id`, `status` y `duration_ms`; puedes
correlacionar un error con la línea de Nginx usando el timestamp.

## Checklist final

- [ ] `/opt/finance/.env` con `chmod 600`.
- [ ] `docker login ghcr.io` funciona.
- [ ] `nginx -t` y certificado válido.
- [ ] `DEPLOY_ENABLED=true`.
- [ ] `/healthz` responde 200 por HTTPS.
- [ ] Backup manual y cron probados.
