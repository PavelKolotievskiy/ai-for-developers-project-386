"""Раздел Владельца: закрытая парой из окружения часть сервиса (ADR-0002).

Роутер подключён всегда, а решает зависимость `require_owner`: нет пары в окружении —
404 (раздела нет, входа наружу не видно), есть пара, но учётные данные не подошли —
401 с подсказкой авторизации. Сессий, cookies и ролей здесь нет.
"""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from ..config import get_settings
from ..services import upcoming_bookings
from ..templating import render
from .pages import SessionDep, page_context

ContextDep = Annotated[dict, Depends(page_context)]

basic_credentials = HTTPBasic(auto_error=False)
CredentialsDep = Annotated[HTTPBasicCredentials | None, Depends(basic_credentials)]


async def require_owner(credentials: CredentialsDep) -> None:
    """Пропускает только владельца общей пары; иначе 401, а без пары — 404."""
    pair = get_settings().owner_pair
    if pair is None:
        raise HTTPException(status_code=404, detail="Страница не найдена")

    username, password = pair
    if credentials is None or not (
        secrets.compare_digest(credentials.username, username)
        and secrets.compare_digest(credentials.password, password)
    ):
        raise HTTPException(
            status_code=401,
            detail="Нужна учётная пара Владельца.",
            headers={"WWW-Authenticate": 'Basic charset="UTF-8"'},
        )


router = APIRouter(prefix="/owner", dependencies=[Depends(require_owner)])


@router.get("/bookings", response_class=HTMLResponse)
async def bookings_page(
    request: Request,
    session: SessionDep,
    ctx: ContextDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> HTMLResponse:
    """Предстоящие Звонки: подтверждённые и ещё не завершившиеся, по времени начала."""
    return render(
        request,
        "owner/bookings.html",
        {**ctx, "bookings": await upcoming_bookings(session, limit=limit)},
    )
