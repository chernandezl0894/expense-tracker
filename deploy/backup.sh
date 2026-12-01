#!/usr/bin/env bash
set -euo pipefail

cd /opt/finance
mkdir -p backups

stamp="$(date +%Y%m%d-%H%M%S)"
target="backups/finance-${stamp}.sql.gz"

docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' | gzip > "$target"
find backups -name 'finance-*.sql.gz' -mtime +14 -delete
echo "backup creado: $target"
