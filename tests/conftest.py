from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

# Тестам не нужен запущенный PostgreSQL: по умолчанию это SQLite-файл pytest.db.
# TEST_DATABASE_URL переключает тесты на настоящий PostgreSQL (так работает CI).
# База разработки (DATABASE_URL из окружения или .env) тестами не используется.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
TEST_DB = Path(__file__).resolve().parents[1] / "pytest.db"

os.environ["DATABASE_URL"] = TEST_DATABASE_URL or f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
os.environ["TIMEZONE"] = "UTC"
os.environ["SLOT_STEP_MINUTES"] = "5"
os.environ["SLOT_LEAD_MINUTES"] = "30"
os.environ["BOOKING_HORIZON_DAYS"] = "60"
os.environ["AUTO_MIGRATE"] = "true"

from app.config import get_settings  # noqa: E402
from app.db import create_engine  # noqa: E402
from app.main import app, lifespan  # noqa: E402
from app.models import Base  # noqa: E402
from app.seed import seed_defaults  # noqa: E402

get_settings.cache_clear()


@pytest.fixture(scope="session")
def schema() -> None:
    """Поднять схему один раз на сессию: DDL на SQLite стоит около двух секунд."""
    if not TEST_DATABASE_URL and TEST_DB.exists():
        TEST_DB.unlink()

    async def prepare() -> None:
        test_engine = create_engine(os.environ["DATABASE_URL"])
        # На PostgreSQL это проверка «схема уже есть», на SQLite — создаёт её заново.
        async with test_engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        await test_engine.dispose()

    asyncio.run(prepare())


async def _clear_data() -> None:
    """Очистить строки, оставив схему: перед каждым тестом база пустая.

    На PostgreSQL — TRUNCATE, потому что схему подняли миграции и портить её нельзя.
    """
    test_engine = create_engine(os.environ["DATABASE_URL"])
    try:
        if TEST_DATABASE_URL:
            tables = ", ".join(reversed(list(Base.metadata.tables)))
            async with test_engine.begin() as connection:
                await connection.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        else:
            for table in reversed(Base.metadata.tables.values()):
                async with test_engine.begin() as connection:
                    await connection.execute(table.delete())
    finally:
        await test_engine.dispose()


@pytest.fixture
def require_postgres() -> None:
    """Пропустить тест, если он запущен не на PostgreSQL."""
    if not TEST_DATABASE_URL:
        pytest.skip("тест требует PostgreSQL: задайте TEST_DATABASE_URL")


@pytest.fixture
async def client(schema: None) -> AsyncIterator[httpx.AsyncClient]:
    """HTTP-клиент поверх приложения с полным циклом lifespan (справочники сеются в lifespan)."""
    await _clear_data()
    async with lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver", follow_redirects=True
        ) as http_client:
            yield http_client


@pytest.fixture
async def session(schema: None) -> AsyncIterator[object]:
    """Сессия БД для тестов сервисного слоя."""
    await _clear_data()
    test_engine = create_engine(os.environ["DATABASE_URL"])
    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_factory() as db_session:
        await seed_defaults(db_session)
        yield db_session
    await test_engine.dispose()
