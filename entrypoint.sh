#!/usr/bin/env sh
set -eu

alembic upgrade head

exec gunicorn \
  --workers 1 \
  --threads 8 \
  --bind 0.0.0.0:8000 \
  --timeout 60 \
  --graceful-timeout 30 \
  wsgi:app
