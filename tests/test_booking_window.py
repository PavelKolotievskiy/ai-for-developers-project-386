"""Границы Окна записи: 14 календарных дней Владельца, сегодняшний день включительно."""

from __future__ import annotations

import re
from datetime import time, timedelta

from sqlalchemy import delete

from app.config import get_settings
from app.models import AvailabilityRule
from app.services import free_slots, get_event_type
from app.time_utils import today_local

SLOT_LINK_RE = re.compile(r'href="(/book/confirm\?[^"]+)"')


async def _owner_available_every_day(session) -> None:
    """Границы окна не должны зависеть от того, какой день недели оказался сегодня."""
    await session.execute(delete(AvailabilityRule))
    for weekday in range(7):
        session.add(AvailabilityRule(weekday=weekday, starts_at=time(9, 0), ends_at=time(18, 0)))
    await session.commit()


async def test_free_time_ends_on_the_last_day_of_the_booking_window(session) -> None:
    """Окно записи — сегодняшний день и 13 следующих: на 14-й день времени уже нет."""
    settings = get_settings()
    await _owner_available_every_day(session)
    event_type = await get_event_type(session, "meeting30")
    assert event_type is not None

    last_day = today_local(settings.timezone) + timedelta(days=settings.booking_horizon_days - 1)

    assert await free_slots(session, event_type, last_day)
    assert await free_slots(session, event_type, last_day + timedelta(days=1)) == []


async def test_calendar_offers_time_on_the_last_day_of_the_window(session, client) -> None:
    """Последний день окна (13-й от сегодня) календарь предлагает как обычно."""
    settings = get_settings()
    await _owner_available_every_day(session)
    last_day = today_local(settings.timezone) + timedelta(days=settings.booking_horizon_days - 1)

    response = await client.get(
        "/book/calendar", params={"event_type": "meeting15", "date": last_day.isoformat()}
    )

    assert response.status_code == 200
    assert SLOT_LINK_RE.search(response.text)


async def test_calendar_names_the_booking_window_for_a_date_beyond_it(session, client) -> None:
    """Дата за окном отклоняется фразой про окно записи, а не молча подменяется."""
    settings = get_settings()
    await _owner_available_every_day(session)
    today = today_local(settings.timezone)
    last_day = today + timedelta(days=settings.booking_horizon_days - 1)
    beyond = today + timedelta(days=settings.booking_horizon_days)

    response = await client.get(
        "/book/calendar", params={"event_type": "meeting15", "date": beyond.isoformat()}
    )

    assert response.status_code == 200
    assert "окно записи" in response.text.lower()
    assert beyond.isoformat() in response.text
    assert f'max="{last_day}"' in response.text
    assert not SLOT_LINK_RE.search(response.text)
