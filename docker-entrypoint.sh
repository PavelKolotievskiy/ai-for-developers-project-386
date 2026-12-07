#!/bin/sh
# Как `mise run start` / `make start`: сначала миграции, потом сервер.
# Аргументы после entrypoint доходят до uvicorn, например:
#   docker run call-calendar --reload
# PORT по умолчанию 1212 — порт деплоя (то же значение в Dockerfile и render.yaml).
# DATABASE_URL от Render (схема postgresql://) правит app/config.py, не этот скрипт.
set -e

alembic upgrade head

exec uvicorn app.main:app --host "${HOST:-0.0.0.0}" --port "${PORT:-1212}" "$@"
