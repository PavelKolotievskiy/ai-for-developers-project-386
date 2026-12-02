from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import get_session
from ..services import list_event_types, upcoming_bookings
from ..templating import render
from ..time_utils import now_utc, today_local

router = APIRouter()

SessionDep = Annotated[AsyncSession, Depends(get_session)]


async def page_context(session: SessionDep) -> dict:
    """Общий контекст всех страниц: меню, часовой пояс, ближайшие записи."""
    settings = get_settings()
    return {
        "now": now_utc(),
        "timezone": settings.timezone,
        "today": today_local(settings.timezone),
        "horizon_days": settings.booking_horizon_days,
        "lead_minutes": settings.slot_lead_minutes,
        "event_types": await list_event_types(session),
        "upcoming_events": await upcoming_bookings(session, limit=6),
    }


@router.get("/", response_class=HTMLResponse)
async def index_page(request: Request, ctx: Annotated[dict, Depends(page_context)]) -> HTMLResponse:
    """Страница с описанием сервиса и кнопкой «Записаться»."""
    return render(request, "index.html", ctx)


@router.get("/events", response_class=HTMLResponse)
async def events_page(
    request: Request,
    session: SessionDep,
    ctx: Annotated[dict, Depends(page_context)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> HTMLResponse:
    """Список предстоящих событий: кто и на когда записан."""
    events = await upcoming_bookings(session, limit=limit)
    return render(request, "events.html", {**ctx, "events": events})
