#!/bin/sh
# Как `mise run start` / `make start`: сначала миграции, потом сервер.
# Аргументы после entrypoint доходят до uvicorn, например:
#   docker run call-calendar --reload
# PORT по умолчанию 1212 — порт деплоя (то же значение в Dockerfile и render.yaml).
# DATABASE_URL от Render (схема postgresql://) правит app/config.py, не этот скрипт.
#
# MIGRATE_STRICT=true — сбой миграций роняет контейнер: так задано на Render и в
# docker-compose.yml, где PostgreSQL обязана быть. Без него миграции только
# предупреждают: проверка Хекслета поднимает образ без PostgreSQL и без DATABASE_URL,
# и контейнер должен дойти до uvicorn, а не умереть на alembic (см. #22).
set -e

if ! alembic upgrade head; then
    echo "warning: alembic upgrade head не прошёл (база недоступна?)" >&2
    if [ "${MIGRATE_STRICT:-false}" = "true" ]; then
        echo "error: MIGRATE_STRICT=true — контейнер останавливается" >&2
        exit 1
    fi
    echo "warning: MIGRATE_STRICT не задан — запускаю сервер без миграций" >&2
fi

exec uvicorn app.main:app --host "${HOST:-0.0.0.0}" --port "${PORT:-1212}" "$@"
