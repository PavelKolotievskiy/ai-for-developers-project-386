from __future__ import annotations

import os
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

# Тесты не требуют запущенного PostgreSQL: поднимаем SQLite-файл.
TEST_DB = Path(__file__).resolve().parents[1] / "pytest.db"

os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{TEST_DB.as_posix()}"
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


def _reset_database() -> None:
    if TEST_DB.exists():
        TEST_DB.unlink()


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    """HTTP-клиент поверх приложения с полным циклом lifespan (схемы + справочники)."""
    _reset_database()
    async with lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver", follow_redirects=True
        ) as http_client:
            yield http_client


@pytest.fixture
async def session() -> AsyncIterator[object]:
    """Сессия БД для тестов сервисного слоя."""
    _reset_database()
    engine = create_engine(os.environ["DATABASE_URL"])
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as db_session:
        await seed_defaults(db_session)
        yield db_session
    await engine.dispose()
