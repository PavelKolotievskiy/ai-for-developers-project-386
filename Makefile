PORT ?= 8000
HOST ?= 0.0.0.0

.PHONY: help setup db migrate dev start test lint format

help:
	@echo "setup   - установить зависимости вместе с dev-инструментами"
	@echo "db      - поднять PostgreSQL в docker compose"
	@echo "migrate - применить миграции (alembic upgrade head)"
	@echo "dev     - запустить сервер с автоперезагрузкой"
	@echo "start   - миграции + запуск сервера (используется для деплоя)"
	@echo "test    - запустить тесты"
	@echo "lint    - проверка кода"
	@echo "format  - форматирование кода"

setup:
	python -m pip install -e ".[dev]"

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
