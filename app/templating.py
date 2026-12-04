from __future__ import annotations

from typing import Any

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from .config import get_settings
from .paths import TEMPLATES_DIR
from .time_utils import iso_utc, to_local, weekday_name

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

# Пути заданы явно: в FastAPI 0.165 обратная генерация URL (url_for) не работает для
# маршрутов, добавленных через include_router. Держим адреса в одном месте.
URLS = {
    "home": "/",
    "booking": "/book",
    "calendar": "/book/calendar",
    "confirm": "/book/confirm",
    "owner": "/owner",
    "owner_bookings": "/owner/bookings",
    "owner_formats": "/owner/formats",
}

templates.env.globals["urls"] = URLS
templates.env.globals["static_url"] = lambda path: f"/static/{path}"


def _local(value):
    return to_local(value, get_settings().timezone)


templates.env.filters["iso"] = iso_utc
templates.env.filters["weekday"] = weekday_name
templates.env.filters["local_date"] = lambda value: _local(value).strftime("%d.%m.%Y")
templates.env.filters["local_time"] = lambda value: _local(value).strftime("%H:%M")
templates.env.filters["local_datetime"] = lambda value: _local(value).strftime("%d.%m.%Y %H:%M")
templates.env.filters["local_weekday"] = lambda value: weekday_name(_local(value).date())
templates.env.filters["duration"] = lambda minutes: f"{minutes} мин"


def render(
    request: Request,
    name: str,
    context: dict[str, Any] | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request, name=name, context=dict(context or {}), status_code=status_code
    )
