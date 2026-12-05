from __future__ import annotations

import asyncio
import os
import sys
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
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
os.environ["BOOKING_HORIZON_DAYS"] = "14"
os.environ["AUTO_MIGRATE"] = "true"

# Раздел Владельца закрыт общей парой из окружения (ADR-0002). По умолчанию пары нет
# (пустые значения = «раздела нет»), чтобы тесты гостевой части не зависели от .env
# разработчика. Помощники owner_credentials/owner_client включают раздел явно.
OWNER_USERNAME = "owner-test"
OWNER_PASSWORD = "shared-secret-pair"
os.environ["OWNER_USERNAME"] = ""
os.environ["OWNER_PASSWORD"] = ""

from app import time_utils  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.db import create_engine  # noqa: E402
from app.main import app, lifespan  # noqa: E402
from app.models import Base  # noqa: E402
from app.seed import seed_defaults  # noqa: E402
from app.time_utils import date_local, to_utc  # noqa: E402

get_settings.cache_clear()

# --- Шов текущего момента ---------------------------------------------------
# Приложение смотрит в системные часы только через `app.time_utils.now_utc`
# (это сторожит тест tests/test_clock_independence.py). Тесты подменяют её
# фиксированным моментом, поэтому ни одна проверка не зависит от того, во сколько
# и в какой день недели её запустили: «сегодня» всегда будний день в середине
# Окна доступности, и у него гарантированно есть старты.
#
# `TEST_FROZEN_NOW` переключает момент — так один и тот же прогон проверяют на
# враждебные часы (выходной 23:50 UTC, будний 17:45 UTC).
SYSTEM_NOW = time_utils.now_utc
DEFAULT_FROZEN_NOW = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)  # четверг
FROZEN_NOW = (
    to_utc(datetime.fromisoformat(os.environ["TEST_FROZEN_NOW"]))
    if os.environ.get("TEST_FROZEN_NOW")
    else DEFAULT_FROZEN_NOW
)
_FAKE_NOWS: set[Callable[[], datetime]] = set()  # все подмены часов, созданные фикстурами


def _freeze_clock(monkeypatch: pytest.MonkeyPatch, moment: datetime) -> datetime:
    """Ставит фиксированный момент вместо часов во все модули, которые их импортировали.

    `from app.time_utils import now_utc` привязывает имя в самом модуле, поэтому одной
    подмены `app.time_utils.now_utc` мало: проходим по sys.modules и меняем имя там, где
    оно указывает на настоящие часы или на уже созданную нами подмену (так `clock_at`
    работает поверх autouse-фикстуры `frozen_now`). Возвращает фиксированный момент.
    """
    frozen = to_utc(moment)

    def now_frozen() -> datetime:
        return frozen

    _FAKE_NOWS.add(now_frozen)
    for module in list(sys.modules.values()):
        current = getattr(module, "now_utc", None)
        if current is SYSTEM_NOW or current in _FAKE_NOWS:
            monkeypatch.setattr(module, "now_utc", now_frozen)
    return frozen


@pytest.fixture(autouse=True)
def frozen_now(monkeypatch: pytest.MonkeyPatch) -> datetime:
    """Фиксированный «сейчас» каждой проверки: часы приложения стоят на `FROZEN_NOW`."""
    return _freeze_clock(monkeypatch, FROZEN_NOW)


@pytest.fixture
def today(frozen_now: datetime) -> date:
    """«Сегодня» в часовом поясе Владельца — по фиксированному моменту тестов."""
    return date_local(frozen_now, get_settings().timezone)


@pytest.fixture
def clock_at(monkeypatch: pytest.MonkeyPatch) -> Callable[[datetime], Iterator[datetime]]:
    """Контекст-менеджер: на время блока ставит часы приложения на заданный момент.

    Нужен проверкам, которые специально играют враждебными часами: выходной 23:50 UTC,
    будний вечер 17:45 UTC.
    """

    @contextmanager
    def move(moment: datetime) -> Iterator[datetime]:
        yield _freeze_clock(monkeypatch, moment)

    return move


@pytest.fixture
def system_clock(monkeypatch: pytest.MonkeyPatch) -> Callable[[], datetime]:
    """На время теста возвращает приложению настоящие часы.

    Так видно, что без переданного момента сервисы по-прежнему берут «сейчас», а не
    значение, зашитое тестами.
    """
    for module in list(sys.modules.values()):
        current = getattr(module, "now_utc", None)
        if current is SYSTEM_NOW or current in _FAKE_NOWS:
            monkeypatch.setattr(module, "now_utc", SYSTEM_NOW)
    return SYSTEM_NOW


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
async def client(schema: None, frozen_now: datetime) -> AsyncIterator[httpx.AsyncClient]:
    """HTTP-клиент поверх приложения с полным циклом lifespan (справочники сеются в lifespan).

    Момент «сейчас» зафиксирован фикстурой `frozen_now`: страницы календаря видят одно и то
    же сегодня при любом времени запуска теста.
    """
    await _clear_data()
    async with lifespan(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://testserver", follow_redirects=True
        ) as http_client:
            yield http_client


@contextmanager
def _owner_pair(username: str | None, password: str | None) -> Iterator[None]:
    """Ставит пару Владельца в окружение и сбрасывает кэш настроек; после блока — как было.

    `get_settings()` кэширован `lru_cache`, поэтому без `cache_clear()` приложение
    продолжило бы видеть настройки предыдущего теста.
    """
    keys = ("OWNER_USERNAME", "OWNER_PASSWORD")
    saved = {key: os.environ.get(key) for key in keys}
    for key, value in zip(keys, (username, password), strict=True):
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value
    get_settings.cache_clear()
    try:
        yield
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        get_settings.cache_clear()


@pytest.fixture
def owner_credentials() -> Iterator[tuple[str, str]]:
    """Пара Владельца задана в окружении; после теста окружение и кэш — как были."""
    with _owner_pair(OWNER_USERNAME, OWNER_PASSWORD):
        yield OWNER_USERNAME, OWNER_PASSWORD


@pytest.fixture
def owner_pair_absent() -> Iterator[None]:
    """Пары Владельца в окружении нет: раздел должен отсутствовать (404)."""
    with _owner_pair(None, None):
        yield


@pytest.fixture
async def owner_client(
    client: httpx.AsyncClient, owner_credentials: tuple[str, str]
) -> AsyncIterator[httpx.AsyncClient]:
    """Помощник раздела Владельца: второй клиент того же приложения с HTTP Basic.

    `client` остаётся гостевым (без учётных данных), поэтому один тест может сравнивать
    открытую часть сервиса с разделом Владельца.
    """
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver",
        follow_redirects=True,
        auth=httpx.BasicAuth(*owner_credentials),
    ) as owner_http:
        yield owner_http


@pytest.fixture
async def client_without_owner_pair(
    client: httpx.AsyncClient, owner_pair_absent: None
) -> httpx.AsyncClient:
    """Гостевой клиент, когда пара Владельца НЕ задана: раздела Владельца нет."""
    return client


@pytest.fixture
async def session(schema: None, frozen_now: datetime) -> AsyncIterator[object]:
    """Сессия БД для тестов сервисного слоя, с фиксированным моментом «сейчас»."""
    await _clear_data()
    test_engine = create_engine(os.environ["DATABASE_URL"])
    session_factory = async_sessionmaker(test_engine, expire_on_commit=False)
    async with session_factory() as db_session:
        await seed_defaults(db_session)
        yield db_session
    await test_engine.dispose()


# --- Сторож гостевого словаря -------------------------------------------------
# Служебные слова, которых не должно быть в тексте для Гостя (словарь интерфейса,
# GLOSSARY.md). Список был дублирован в пяти файлах тестов — теперь он один.
# Сравнение по основе и без регистра: «владел» ловит «Владелец» и «Владельца»,
# «слот» ловит любую форму слова.
GUEST_STEMS = ("слот", "владел", "встреч", "тип события", "предстоящие события")


def _assert_guest_vocabulary(page: str) -> None:
    """Падает с именем основы, если служебное слово просочилось в гостевой текст."""
    lowered = page.lower()
    for stem in GUEST_STEMS:
        assert stem not in lowered, f"{stem!r} появилось в гостевом тексте"


@pytest.fixture
def guest_vocabulary() -> Callable[[str], None]:
    """Общая проверка слов гостевых страниц: один список основ на все тесты."""
    return _assert_guest_vocabulary
