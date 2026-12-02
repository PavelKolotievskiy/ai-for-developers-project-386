"""Защита от пересечений записей на уровне PostgreSQL.

Ограничение `bookings_no_overlap` (EXCLUDE USING gist) создаёт миграция Alembic,
поэтому тесты имеют смысл только на PostgreSQL со схемой из миграций:

    docker compose up -d db
    alembic upgrade head
    TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/call_calendar pytest
"""

from __future__ import annotations

import datetime as dt
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.models import STATUS_CANCELLED, STATUS_CONFIRMED

CONSTRAINT_NAME = "bookings_no_overlap"

INSERT_BOOKING = text(
    """
    INSERT INTO bookings (id, event_type_id, starts_at, ends_at, guest_name, guest_email, status)
    VALUES (:id, :event_type_id, :starts_at, :ends_at, :guest_name, :guest_email, :status)
    """
)


async def _meeting15_id(session) -> int:
    event_type_id = await session.scalar(
        text("SELECT id FROM event_types WHERE slug = 'meeting15'")
    )
    assert event_type_id is not None, "справочник не заполнен"
    return event_type_id


async def _insert(
    session,
    *,
    event_type_id: int,
    starts_at: dt.datetime,
    minutes: int,
    status: str,
    email: str,
) -> None:
    await session.execute(
        INSERT_BOOKING,
        {
            "id": uuid.uuid4(),
            "event_type_id": event_type_id,
            "starts_at": starts_at,
            "ends_at": starts_at + dt.timedelta(minutes=minutes),
            "guest_name": "Гость",
            "guest_email": email,
            "status": status,
        },
    )
    await session.commit()


async def _require_guard(session) -> None:
    has_guard = await session.scalar(
        text("SELECT 1 FROM pg_constraint WHERE conname = :name"), {"name": CONSTRAINT_NAME}
    )
    if not has_guard:
        pytest.skip("схема поднята без миграций: примените alembic upgrade head")


async def test_confirmed_bookings_cannot_overlap(session, require_postgres) -> None:
    """Две подтверждённые записи в одно время — гонка двух пользователей: Postgres её не даст."""
    await _require_guard(session)
    event_type_id = await _meeting15_id(session)
    starts = dt.datetime(2026, 12, 3, 10, 0, tzinfo=dt.UTC)

    await _insert(
        session,
        event_type_id=event_type_id,
        starts_at=starts,
        minutes=15,
        status=STATUS_CONFIRMED,
        email="first@example.com",
    )

    with pytest.raises(IntegrityError, match=CONSTRAINT_NAME):
        await _insert(
            session,
            event_type_id=event_type_id,
            starts_at=starts + dt.timedelta(minutes=5),
            minutes=15,
            status=STATUS_CONFIRMED,
            email="second@example.com",
        )

    await session.rollback()


async def test_cancelled_bookings_do_not_block_a_slot(session, require_postgres) -> None:
    """Ограничение действует только на статус confirmed: отменённая запись слот не занимает."""
    await _require_guard(session)
    event_type_id = await _meeting15_id(session)
    starts = dt.datetime(2026, 12, 3, 10, 0, tzinfo=dt.UTC)

    await _insert(
        session,
        event_type_id=event_type_id,
        starts_at=starts,
        minutes=15,
        status=STATUS_CANCELLED,
        email="cancelled@example.com",
    )
    await _insert(
        session,
        event_type_id=event_type_id,
        starts_at=starts,
        minutes=15,
        status=STATUS_CONFIRMED,
        email="confirmed@example.com",
    )

    confirmed = await session.scalar(
        text("SELECT count(*) FROM bookings WHERE status = :status"), {"status": STATUS_CONFIRMED}
    )
    assert confirmed == 1
