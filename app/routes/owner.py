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

from fastapi import APIRouter, Depends, Form, Header, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError

from ..config import get_settings
from ..schemas import FormatForm
from ..services import (
    SlugAlreadyUsedError,
    create_event_type,
    load_rules,
    longest_window_minutes,
    summarize_rules,
    upcoming_bookings,
)
from ..templating import URLS, render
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

# Ошибки проверки называют поле по-русски — как на шаге подтверждения Гостя.
FIELD_LABELS = {
    "slug": "Slug",
    "label": "Название",
    "description": "Описание",
    "duration_minutes": "Длительность",
}

# Отказ называет и ограничение поля: Владельцу не нужно помнить пределы формы.
FIELD_RULES = {
    "slug": "строчные латинские буквы, цифры и дефис, от 2 до 32 знаков",
    "label": "не короче 2 и не длиннее 120 знаков",
    "description": "не короче 1 и не длиннее 500 знаков",
    "duration_minutes": "целое число от 1 до 480 минут",
}

# Пустая форма: те же имена полей, что и у заполненной, чтобы страницу рисовать одним способом.
EMPTY_FORM = {"slug": "", "label": "", "description": "", "duration_minutes": ""}


def _humanize(error: dict) -> str:
    """Отказ проверки формы Владельца: «Название: не длиннее 120 знаков»."""
    field = ".".join(str(part) for part in error["loc"]) or "форма"
    label = FIELD_LABELS.get(field, field)
    return f"{label}: {FIELD_RULES.get(field, error['msg'])}"


async def formats_context(session: SessionDep, ctx: dict) -> dict:
    """Список Форматов плюс предупреждение: какие из них ничего не предложат Гостю.

    Длительность больше самого длинного Окна доступности — значит Свободного времени у
    такого Формата не будет никогда. Это предупреждение, а не отказ: Формат сохранён.
    """
    capacity = await longest_window_minutes(session, first_day=ctx["today"])
    return {
        **ctx,
        "window_capacity": capacity,
        "formats_without_offer": [
            event_type
            for event_type in ctx["event_types"]
            if event_type.duration_minutes > capacity
        ],
    }


async def _formats_home(
    request: Request,
    ctx: dict,
    session: SessionDep,
    *,
    errors: list[str] | None = None,
    form: dict[str, str] | None = None,
    status_code: int = 200,
) -> HTMLResponse:
    """Страница Форматов: список, форма создания и предупреждения.

    Отказ возвращает Владельцу его заполненную форму — править нужно только то поле,
    о котором говорит ошибка.
    """
    return render(
        request,
        "owner/home.html",
        {
            **await formats_context(session, ctx),
            "errors": errors or [],
            "form": form or EMPTY_FORM,
        },
        status_code=status_code,
    )


@router.get("", response_class=HTMLResponse)
async def home_page(
    request: Request,
    ctx: ContextDep,
    session: SessionDep,
) -> HTMLResponse:
    """Начало раздела Владельца: Форматы звонка, какие он ведёт."""
    return await _formats_home(request, ctx, session)


@router.post("/formats", response_class=HTMLResponse)
async def create_format(
    request: Request,
    ctx: ContextDep,
    session: SessionDep,
    slug: Annotated[str, Form()] = "",
    label: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
    duration_minutes: Annotated[str, Form()] = "",
) -> HTMLResponse:
    """Владелец создаёт Формат звонка: свой slug, название, описание, длительность.

    Успех — 303 на список Форматов, где новый Формат уже виден Гостю. Занятый slug и
    прочие ошибки проверки — 422 с текстом, который называет поле.
    """
    raw = {
        "slug": slug,
        "label": label,
        "description": description,
        "duration_minutes": duration_minutes,
    }

    try:
        payload = FormatForm.model_validate(raw)
    except ValidationError as error:
        return await _formats_home(
            request,
            ctx,
            session,
            errors=[_humanize(item) for item in error.errors()],
            form=raw,
            status_code=422,
        )

    try:
        await create_event_type(session, **payload.model_dump())
    except SlugAlreadyUsedError as refusal:
        # slug занят: текст отказа человеческий, имена ограничений базы Владельцу не видны.
        return await _formats_home(
            request,
            ctx,
            session,
            errors=[f"{FIELD_LABELS['slug']}: {refusal}"],
            form=raw,
            status_code=422,
        )

    return RedirectResponse(url=URLS["owner"], status_code=303)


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
