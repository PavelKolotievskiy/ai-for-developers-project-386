from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Path, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError

from ..config import get_settings
from ..models import EventType
from ..schemas import BookingForm
from ..services import (
    BookingError,
    SlotUnavailableError,
    create_booking,
    ensure_slot_free,
    free_slots,
    get_booking,
    get_event_type,
    load_rules,
    next_available_day,
)
from ..templating import render
from ..time_utils import parse_date, parse_utc, weekday_name
from .pages import SessionDep, page_context

router = APIRouter(prefix="/book")

FIELD_LABELS = {
    "event_type": "Формат звонка",
    "starts_at": "Дата и время",
    "guest_name": "Имя",
    "guest_email": "Email",
    "guest_comment": "Комментарий",
}

ContextDep = Annotated[dict, Depends(page_context)]


def _humanize(error: dict) -> str:
    field = ".".join(str(part) for part in error["loc"]) or "форма"
    return f"{FIELD_LABELS.get(field, field)}: {error['msg']}"


async def _confirm_error(
    request: Request,
    ctx: dict,
    selected_type: EventType | None,
    message: str,
    status_code: int,
    *,
    guest_name: str = "",
    guest_email: str = "",
    guest_comment: str | None = None,
) -> HTMLResponse:
    return render(
        request,
        "book/confirm.html",
        {
            **ctx,
            "selected_type": selected_type,
            "slot": None,
            "errors": [message],
            "form_name": guest_name,
            "form_email": guest_email,
            "form_comment": guest_comment or "",
        },
        status_code=status_code,
    )


@router.get("", response_class=HTMLResponse)
async def choose_type(request: Request, ctx: ContextDep) -> HTMLResponse:
    """Шаг 1: выбор формата звонка — 15 или 30 минут."""
    return render(request, "book/type.html", ctx)


@router.get("/calendar", response_class=HTMLResponse)
async def calendar_page(
    request: Request,
    event_type: Annotated[str, Query()],
    ctx: ContextDep,
    session: SessionDep,
    date_value: Annotated[str | None, Query(alias="date")] = None,
) -> HTMLResponse:
    """Шаг 2: календарь свободного времени выбранного дня."""
    settings = get_settings()
    selected_type = await get_event_type(session, event_type)
    if selected_type is None:
        return render(
            request,
            "book/type.html",
            {**ctx, "error": "Неизвестный формат звонка. Выберите один из предложенных."},
            status_code=404,
        )

    rules = await load_rules(session)
    min_date = ctx["today"]
    # Окно записи начинается сегодня включительно: горизонт 14 — это сегодня и 13 следующих дней.
    max_date = min_date + timedelta(days=settings.booking_horizon_days - 1)
    error: str | None = None

    def nearest_open_day(start: date) -> date | None:
        """Ближайший день приёма не позже границы окна записи."""
        horizon_days = max_date.toordinal() - start.toordinal() + 1
        if horizon_days < 1:
            return None
        return next_available_day(start, rules, horizon_days=horizon_days)

    if date_value:
        try:
            selected_date = parse_date(date_value)
        except ValueError:
            selected_date, error = min_date, "Некорректная дата — показываем ближайшую подходящую."
    else:
        selected_date = nearest_open_day(min_date) or min_date

    if selected_date < min_date:
        selected_date = nearest_open_day(min_date) or min_date
        error = (
            f"Эта дата уже прошла — показываем ближайшую подходящую дату в окне записи: "
            f"{selected_date} ({weekday_name(selected_date)})."
        )
    elif selected_date > max_date:
        error = (
            f"Окно записи — ближайшие {settings.booking_horizon_days} календарных дней, "
            f"до {max_date} включительно. Эта дата уже за его границей."
        )

    slots = await free_slots(session, selected_type, selected_date, now=ctx["now"])
    if not slots:
        # Выходной или день вне часов приёма: подсказываем ближайший день внутри окна записи.
        nearest = nearest_open_day(selected_date + timedelta(days=1))
        if nearest is not None:
            hint = (
                f"На {selected_date} ({weekday_name(selected_date)}) свободного времени нет. "
                f"Ближайшая дата в окне записи — {nearest} ({weekday_name(nearest)})."
            )
            error = f"{error} {hint}" if error else hint
    return render(
        request,
        "book/calendar.html",
        {
            **ctx,
            "selected_type": selected_type,
            "selected_date": selected_date,
            "min_date": min_date,
            "max_date": max_date,
            "slots": slots,
            "error": error,
        },
    )


@router.get("/confirm", response_class=HTMLResponse)
async def confirm_page(
    request: Request,
    event_type: Annotated[str, Query()],
    starts_at: Annotated[str, Query()],
    ctx: ContextDep,
    session: SessionDep,
) -> HTMLResponse:
    """Шаг 3: подтверждение выбранного времени."""
    settings = get_settings()
    selected_type = await get_event_type(session, event_type)
    if selected_type is None:
        return render(
            request, "book/type.html", {**ctx, "error": "Неизвестный формат звонка."}, 404
        )

    try:
        slot_start = parse_utc(starts_at, settings.timezone)
        slot = await ensure_slot_free(session, selected_type, slot_start, now=ctx["now"])
    except (SlotUnavailableError, ValueError) as error:
        message = str(error) if not isinstance(error, ValueError) else "Некорректное время."
        return await _confirm_error(request, ctx, selected_type, message, 409)

    return render(
        request,
        "book/confirm.html",
        {
            **ctx,
            "selected_type": selected_type,
            "slot": slot,
            "errors": [],
            "form_name": "",
            "form_email": "",
            "form_comment": "",
        },
    )


@router.post("", response_class=HTMLResponse)
async def create_booking_page(
    request: Request,
    event_type: Annotated[str, Form()],
    starts_at: Annotated[str, Form()],
    guest_name: Annotated[str, Form()],
    guest_email: Annotated[str, Form()],
    ctx: ContextDep,
    session: SessionDep,
    guest_comment: Annotated[str | None, Form()] = None,
) -> HTMLResponse:
    """Шаг 4: сохраняем запись и показываем подтверждение."""
    settings = get_settings()

    try:
        payload = BookingForm.model_validate(
            {
                "event_type": event_type,
                "starts_at": starts_at,
                "guest_name": guest_name,
                "guest_email": guest_email,
                "guest_comment": guest_comment,
            }
        )
    except ValidationError as error:
        selected_type = await get_event_type(session, event_type)
        return render(
            request,
            "book/confirm.html",
            {
                **ctx,
                "selected_type": selected_type,
                "slot": None,
                "errors": [_humanize(item) for item in error.errors()],
                "form_name": guest_name,
                "form_email": guest_email,
                "form_comment": guest_comment or "",
            },
            status_code=422,
        )

    selected_type = await get_event_type(session, payload.event_type)
    if selected_type is None:
        return render(
            request, "book/type.html", {**ctx, "error": "Неизвестный формат звонка."}, 404
        )

    try:
        booking = await create_booking(
            session,
            event_type=selected_type,
            starts_at=parse_utc(payload.starts_at, settings.timezone),
            guest_name=payload.guest_name,
            guest_email=payload.guest_email,
            guest_comment=payload.guest_comment,
            now=ctx["now"],
        )
    except (BookingError, ValueError) as error:
        message = str(error) or "Проверьте выбранное время."
        return await _confirm_error(
            request,
            ctx,
            selected_type,
            message,
            409,
            guest_name=guest_name,
            guest_email=guest_email,
            guest_comment=guest_comment,
        )

    return RedirectResponse(url=f"/book/{booking.id}", status_code=303)


@router.get("/{booking_id}", response_class=HTMLResponse)
async def booking_page(
    request: Request,
    booking_id: Annotated[uuid.UUID, Path()],
    ctx: ContextDep,
    session: SessionDep,
) -> HTMLResponse:
    """Готово: запись подтверждена."""
    booking = await get_booking(session, booking_id)
    if booking is None:
        return render(request, "404.html", ctx, status_code=404)
    return render(request, "book/success.html", {**ctx, "booking": booking})
