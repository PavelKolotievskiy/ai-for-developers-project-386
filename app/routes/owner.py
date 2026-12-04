"""Раздел Владельца: закрытая парой из окружения часть сервиса (ADR-0002).

Роутер подключён всегда, а решает зависимость `require_owner`: нет пары в окружении —
404 (раздела нет, входа наружу не видно), есть пара, но учётные данные не подошли —
401 с подсказкой авторизации. Сессий, cookies и ролей здесь нет.
"""

from __future__ import annotations

import binascii
from base64 import b64decode
from secrets import compare_digest
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse

from ..config import get_settings
from ..services import load_rules, summarize_rules, upcoming_bookings
from ..templating import render
from .pages import MomentDep, SessionDep, page_context

AUTHENTICATION_HINT = 'Basic charset="UTF-8"'


async def owner_context(session: SessionDep, now: MomentDep) -> dict:
    """Контекст раздела Владельца: тот же, что видит Гость, плюс его Окна доступности."""
    return {
        **await page_context(session, now),
        "availability_windows": summarize_rules(await load_rules(session)),
    }


ContextDep = Annotated[dict, Depends(owner_context)]


def _basic_pair(authorization: str | None) -> tuple[str, str] | None:
    """Логин и пароль из заголовка Authorization или None, если корректной Basic-пары там нет.

    Разбираем сами: `fastapi.security.HTTPBasic` декодирует пару как ASCII и ответил бы
    401 даже там, где раздела Владельца нет (и не пустил бы пароль не на латинице).
    """
    if not authorization:
        return None
    scheme, _, parameter = authorization.partition(" ")
    if scheme.lower() != "basic" or not parameter:
        return None
    try:
        # RFC 7617: кодировку пароля выбирает клиент, по умолчанию UTF-8.
        login, separator, password = b64decode(parameter).decode("utf-8").partition(":")
    except (binascii.Error, UnicodeDecodeError, ValueError):
        return None
    if not separator:
        return None
    return login, password


def _matches(credentials: tuple[str, str], pair: tuple[str, str]) -> bool:
    """Сравнение постоянное по времени; байты, потому что пароль не обязан быть ASCII."""
    login, password = credentials
    owner_login, owner_password = pair
    return compare_digest(login.encode("utf-8"), owner_login.encode("utf-8")) and compare_digest(
        password.encode("utf-8"), owner_password.encode("utf-8")
    )


async def require_owner(
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> None:
    """Пропускает только владельца общей пары: без пары в окружении — 404, иначе 401."""
    pair = get_settings().owner_pair
    if pair is None:
        raise HTTPException(status_code=404, detail="Страница не найдена")

    credentials = _basic_pair(authorization)
    if credentials is None or not _matches(credentials, pair):
        raise HTTPException(
            status_code=401,
            detail="Нужна учётная пара Владельца.",
            headers={"WWW-Authenticate": AUTHENTICATION_HINT},
        )


router = APIRouter(prefix="/owner", dependencies=[Depends(require_owner)])


@router.get("", response_class=HTMLResponse)
async def home_page(
    request: Request,
    ctx: ContextDep,
) -> HTMLResponse:
    """Начало раздела Владельца: Форматы звонка, какие он ведёт."""
    return render(request, "owner/home.html", ctx)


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
        {**ctx, "bookings": await upcoming_bookings(session, moment=ctx["now"], limit=limit)},
    )
