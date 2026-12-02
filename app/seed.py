from __future__ import annotations

from datetime import time

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import AvailabilityRule, EventType

EVENT_TYPE_ROWS: list[dict] = [
    {"slug": "meeting15", "label": "Встреча на 15 минут", "duration_minutes": 15},
    {"slug": "meeting30", "label": "Встреча на 30 минут", "duration_minutes": 30},
]

# Понедельник–пятница, 09:00–12:00 и 14:00–18:00 локального времени владельца
AVAILABILITY_ROWS: list[dict] = [
    {"weekday": weekday, "starts_at": time(9, 0), "ends_at": time(12, 0)} for weekday in range(5)
] + [{"weekday": weekday, "starts_at": time(14, 0), "ends_at": time(18, 0)} for weekday in range(5)]


async def seed_defaults(session: AsyncSession) -> bool:
    """Заполняет справочники при первом запуске. Возвращает True, если что-то добавили."""
    existing = await session.scalar(select(func.count()).select_from(EventType))
    if existing:
        return False

    session.add_all([EventType(**row) for row in EVENT_TYPE_ROWS])
    session.add_all([AvailabilityRule(**row) for row in AVAILABILITY_ROWS])
    await session.commit()
    return True
