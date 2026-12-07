#!/bin/sh
# Как `mise run start` / `make start`: сначала миграции, потом сервер.
# Аргументы после entrypoint доходят до uvicorn, например:
#   docker run call-calendar --reload
set -e

alembic upgrade head

exec uvicorn app.main:app --host "${HOST:-0.0.0.0}" --port "${PORT:-8000}" "$@"
