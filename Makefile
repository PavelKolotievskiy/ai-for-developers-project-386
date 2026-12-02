PORT ?= 8000
HOST ?= 0.0.0.0

.PHONY: help setup hooks db migrate dev start test lint format check migrations

help:
	@echo "setup   - установить зависимости вместе с dev-инструментами"
	@echo "hooks   - включить git-хуки из каталога hooks/"
	@echo "db      - поднять PostgreSQL в docker compose"
	@echo "migrate - применить миграции (alembic upgrade head)"
	@echo "dev     - запустить сервер с автоперезагрузкой"
	@echo "start   - миграции + запуск сервера (используется для деплоя)"
	@echo "test    - запустить тесты"
	@echo "lint    - проверка кода"
	@echo "format  - форматирование кода"
	@echo "migrations - поднять и откатить миграции на отдельной базе"
	@echo "check   - все проверки: lint, test, migrations (то же делает CI и хук)"

setup:
	python -m pip install -e ".[dev]"

hooks:
	git config core.hooksPath hooks

db:
	docker compose up -d db

migrate:
	alembic upgrade head

dev:
	uvicorn app.main:app --reload --host $(HOST) --port $(PORT)

start:
	alembic upgrade head
	uvicorn app.main:app --host $(HOST) --port $(PORT)

test:
	pytest

lint:
	ruff check .
	ruff format --check .

format:
	ruff format .
	ruff check --fix .

migrations:
	DATABASE_URL=sqlite+aiosqlite:///migrate-check.db AUTO_MIGRATE=false alembic upgrade head
	DATABASE_URL=sqlite+aiosqlite:///migrate-check.db AUTO_MIGRATE=false alembic downgrade base
	rm -f migrate-check.db

check: lint test migrations
