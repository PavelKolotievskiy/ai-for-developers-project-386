from __future__ import annotations

from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..config import Settings, get_settings
from ..models import STATUS_CONFIRMED, AvailabilityRule, Booking, EventType
from ..time_utils import UTC, get_timezone, now_utc, to_utc
from .slots import (
    Rule,
    Slot,
    SlotOptions,
    Span,
    find_free_slots,
    is_free,
    next_available_day,
)

__all__ = [
    "BookingError",
    "SlotUnavailableError",
    "UnknownEventTypeError",
    "create_booking",
    "ensure_slot_free",
    "format_is_retired",
    "free_slots",
    "get_event_type",
    "list_event_types",
    "load_rules",
    "next_available_day",
    "slot_options",
    "spans_in_range",
    "upcoming_bookings",
]


class BookingError(Exception):
    """Ошибка записи с готовым текстом для пользователя."""


class UnknownEventTypeError(BookingError):
    pass


class SlotUnavailableError(BookingError):
    pass


def slot_options(settings: Settings) -> SlotOptions:
    return SlotOptions(
        step_minutes=settings.slot_step_minutes,
        lead_minutes=settings.slot_lead_minutes,
    )


async def list_event_types(session: AsyncSession, *, on_sale_only: bool = True) -> list[EventType]:
    """Справочник Форматов по длительности.

    `on_sale_only` по умолчанию True — это витрина Гостя: снятый с продажи Формат в неё
    не попадает. Раздел Владельца передаёт False и видит справочник целиком.
    """
    query = select(EventType).order_by(EventType.duration_minutes)
    if on_sale_only:
        query = query.where(EventType.is_active)
    result = await session.execute(query)
    return list(result.scalars())


async def get_event_type(
    session: AsyncSession, slug: str, *, on_sale_only: bool = True
) -> EventType | None:
    """Формат по slug — адресу Формата в ссылке Гостя.

    Снятый с продажи Формат Гость не находит (None): его календарь и шаг подтверждения
    отвечают 404. Владельцу нужен снятый Формат — он передаёт `on_sale_only=False`.
    """
    query = select(EventType).where(EventType.slug == slug)
    if on_sale_only:
        query = query.where(EventType.is_active)
    return await session.scalar(query)


async def format_is_retired(session: AsyncSession, slug: str) -> bool:
    """True, если Формат с таким slug существует, но снят с продажи.

    Нужна отказу Гостя: «такого Формата нет» и «этот Формат больше не предлагается» —
    разные человеческие тексты.
    """
    found = await session.scalar(select(EventType.is_active).where(EventType.slug == slug))
    return found is False


async def load_rules(session: AsyncSession) -> list[Rule]:
    result = await session.execute(
        select(AvailabilityRule).order_by(AvailabilityRule.weekday, AvailabilityRule.starts_at)
    )
    return [
        Rule(weekday=rule.weekday, starts_at=rule.starts_at, ends_at=rule.ends_at)
        for rule in result.scalars()
    ]


async def upcoming_bookings(
    session: AsyncSession, *, moment: datetime | None = None, limit: int = 20
) -> list[Booking]:
    """Предстоящие записи: `moment` — «сейчас», по умолчанию настоящие часы.

    Формат Записи может быть снят с продажи: снятие не удаляет Записи, поэтому повестка
    Владельца показывает их как прежде — с названием Формата и его собственной длительностью.
    """
    now = to_utc(moment) if moment is not None else now_utc()
    result = await session.execute(
        select(Booking)
        .options(selectinload(Booking.event_type))
        .where(
            Booking.status == STATUS_CONFIRMED,
            Booking.ends_at >= now,
        )
        .order_by(Booking.starts_at)
        .limit(limit)
    )
    return list(result.scalars())


async def get_booking(session: AsyncSession, booking_id) -> Booking | None:
    result = await session.execute(
        select(Booking).options(selectinload(Booking.event_type)).where(Booking.id == booking_id)
    )
    return result.scalar_one_or_none()


async def spans_in_range(session: AsyncSession, start_day: date, end_day: date) -> list[Span]:
    """Записи, которые могут пересекаться с диапазоном дней владельца."""
    settings = get_settings()
    tz = get_timezone(settings.timezone)
    range_start = datetime.combine(start_day, time.min, tzinfo=tz).astimezone(UTC)
    range_end = datetime.combine(end_day, time.max, tzinfo=tz).astimezone(UTC)
    result = await session.execute(
        select(Booking.starts_at, Booking.ends_at).where(
            Booking.status == STATUS_CONFIRMED,
            Booking.starts_at < range_end + timedelta(days=1),
            Booking.ends_at > range_start - timedelta(days=1),
        )
    )
    return [Span(starts_at=starts_at, ends_at=ends_at) for starts_at, ends_at in result]


async def free_slots(
    session: AsyncSession, event_type: EventType, day: date, *, now: datetime | None = None
) -> list[Slot]:
    """Свободные слоты дня для выбранного формата звонка.

    `now` — момент, от которого считают окно записи и запас старта; без него — настоящие часы.

    Снятый с продажи Формат не имеет Свободного времени: Гость до него не доходит
    (`get_event_type` его не отдаёт), а прямая попытка занимает время и получает отказ.
    """
    if not event_type.is_active:
        return []

    settings = get_settings()
    return find_free_slots(
        day=day,
        rules=await load_rules(session),
        duration_minutes=event_type.duration_minutes,
        tz=get_timezone(settings.timezone),
        bookings=await spans_in_range(session, day, day),
        options=slot_options(settings),
        horizon_days=settings.booking_horizon_days,
        now=now,
    )


async def ensure_slot_free(
    session: AsyncSession,
    event_type: EventType,
    starts_at: datetime,
    *,
    now: datetime | None = None,
) -> Slot:
    """Возвращает слот или падает с понятной ошибкой, если слота нет в продаже.

    `now` задаёт момент продажи: тот же шов, что у `free_slots`.
    """
    settings = get_settings()
    starts_utc = to_utc(starts_at)
    day = starts_utc.astimezone(get_timezone(settings.timezone)).date()
    slots = await free_slots(session, event_type, day, now=now)
    if not is_free(starts_utc, slots):
        raise SlotUnavailableError("Это время уже занято или недоступно. Выберите другое время.")
    return next(slot for slot in slots if slot.starts_at == starts_utc)


async def create_booking(
    session: AsyncSession,
    *,
    event_type: EventType,
    starts_at: datetime,
    guest_name: str,
    guest_email: str,
    guest_comment: str | None = None,
    now: datetime | None = None,
) -> Booking:
    """Создаёт запись. `now` — момент проверки слота, по умолчанию настоящие часы.

    `guest_comment` — необязательный комментарий Гостя: пустой текст становится None,
    чтобы «без комментария» и «пустая строка» были одним состоянием.
    """
    slot = await ensure_slot_free(session, event_type, starts_at, now=now)
    comment = (guest_comment or "").strip()
    booking = Booking(
        event_type_id=event_type.id,
        starts_at=slot.starts_at,
        ends_at=slot.ends_at,
        guest_name=guest_name.strip(),
        guest_email=guest_email.strip().lower(),
        guest_comment=comment or None,
        status=STATUS_CONFIRMED,
    )
    session.add(booking)
    try:
        await session.commit()
    except IntegrityError as error:
        # Гонка двух пользователей: PostgreSQL отклоняет пересекающийся интервал.
        await session.rollback()
        raise SlotUnavailableError(
            "Это время только что заняли. Выберите другое свободное время."
        ) from error
    await session.refresh(booking)
    return booking
