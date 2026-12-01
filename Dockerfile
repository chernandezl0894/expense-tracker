# syntax=docker/dockerfile:1.7

FROM node:22-alpine AS css
WORKDIR /src
COPY package.json package-lock.json postcss.config.js ./
RUN npm ci
COPY assets ./assets
RUN npm run css:build

FROM python:3.13-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin app

COPY pyproject.toml README.md ./
COPY app ./app
RUN pip install .

COPY alembic.ini wsgi.py entrypoint.sh ./
COPY migrations ./migrations
COPY --from=css /src/app/static/css/app.css ./app/static/css/app.css
RUN chmod +x entrypoint.sh

USER app
EXPOSE 8000

CMD ["./entrypoint.sh"]
