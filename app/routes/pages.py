from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import get_session
from ..services import (
    list_event_types,
    load_rules,
    nearest_free_time,
    summarize_rules,
    upcoming_bookings,
)
from ..templating import render
from ..time_utils import now_utc, today_local

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def page_context(session: SessionDep) -> dict:
    """Общий контекст всех страниц: меню, часовой пояс, форматы звонка."""
    settings = get_settings()
    return {
        "now": now_utc(),
        "timezone": settings.timezone,
        "today": today_local(settings.timezone),
        "horizon_days": settings.booking_horizon_days,
        "lead_minutes": settings.slot_lead_minutes,
        "event_types": await list_event_types(session),
    }


@router.get("/", response_class=HTMLResponse)
async def index_page(
    request: Request,
    session: SessionDep,
    ctx: Annotated[dict, Depends(page_context)],
) -> HTMLResponse:
    """Страница с описанием сервиса и кнопкой «Записаться»."""
    return render(
        request,
        "index.html",
        {
            **ctx,
            "nearest_free": await nearest_free_time(session, ctx["event_types"]),
            "availability_windows": summarize_rules(await load_rules(session)),
        },
    )


@router.get("/events", response_class=HTMLResponse)
async def events_page(
    request: Request,
    session: SessionDep,
    ctx: Annotated[dict, Depends(page_context)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> HTMLResponse:
    """Список ближайших записей: кто и на когда записан."""
    events = await upcoming_bookings(session, limit=limit)
    return render(request, "events.html", {**ctx, "events": events})
