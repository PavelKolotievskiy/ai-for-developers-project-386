"""Создание Формата звонка руками Владельца (HTTP-шов раздела Владельца).

Slug — канонический адрес Формата: его выбирает Владелец и позже не меняет, поэтому
занятый slug — отказ с человеческим текстом, а не сообщение об ограничении базы.
Проверка сервиса — первая линия, уникальность `event_types.slug` — невидимая вторая
на случай гонки двух созданий.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..models import EventType

__all__ = [
    "SLUG_TAKEN_MESSAGE",
    "FormatError",
    "SlugAlreadyUsedError",
    "create_event_type",
    "slug_is_taken",
]

#: Отказ для Владельца: имена ограничений базы сюда не попадают.
SLUG_TAKEN_MESSAGE = (
    "идентификатор уже используется другим Форматом — выберите другой slug, "
    "ссылка Гостя на Формат должна оставаться уникальной"
)


class FormatError(Exception):
    """Отказ создания Формата с готовым текстом для Владельца."""


class SlugAlreadyUsedError(FormatError):
    """Slug занят: ссылка Гостя на Формат должна оставаться уникальной."""


async def slug_is_taken(session: AsyncSession, slug: str) -> bool:
    """Первая линия проверки: этот slug уже числится в справочнике форматов."""
    found = await session.scalar(select(EventType.id).where(EventType.slug == slug))
    return found is not None


async def create_event_type(
    session: AsyncSession,
    *,
    slug: str,
    label: str,
    description: str,
    duration_minutes: int,
) -> EventType:
    """Добавляет Формат звонка в справочник.

    Занятый slug даёт `SlugAlreadyUsedError` с человеческим текстом — Владелец не
    видит имён ограничений базы.
    """
    if await slug_is_taken(session, slug):
        raise SlugAlreadyUsedError(SLUG_TAKEN_MESSAGE)

    event_type = EventType(
        slug=slug,
        label=label,
        description=description,
        duration_minutes=duration_minutes,
    )
    session.add(event_type)
    try:
        await session.commit()
    except IntegrityError as error:
        # Гонка двух созданий: базу спасает уникальность slug, Владельцу — тот же текст.
        await session.rollback()
        raise SlugAlreadyUsedError(SLUG_TAKEN_MESSAGE) from error
    await session.refresh(event_type)
    return event_type
