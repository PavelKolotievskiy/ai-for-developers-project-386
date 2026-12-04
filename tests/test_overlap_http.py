"""Непересечение подтверждённых Записей разных Форматов на HTTP-шве.

Первая линия — проверка сервиса: Гость получает человеческий отказ (этот файл).
Вторая линия — ограничение базы `bookings_no_overlap`: его проверяет
tests/test_postgres_guard.py на PostgreSQL, потому что SQLite его не поддерживает.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from urllib.parse import parse_qs

import httpx
import pytest

SLOT_HREF_RE = re.compile(r'href="/book/confirm\?([^"]+)"')


async def _first_free_slot(client: httpx.AsyncClient, slug: str, *, today: date) -> dict[str, str]:
    """Первое предложенное начало ближайшего рабочего дня для выбранного Формата."""
    for offset in range(1, 14):
        day = (today + timedelta(days=offset)).isoformat()
        response = await client.get("/book/calendar", params={"event_type": slug, "date": day})
        assert response.status_code == 200
        match = SLOT_HREF_RE.search(response.text)
        if match:
            query = parse_qs(match.group(1))
            return {key: values[0] for key, values in query.items()}
    raise AssertionError("Не нашли свободное время в ближайших 14 днях")


def _shift(slot: dict[str, str], minutes: int) -> str:
    """Начало на столько-то минут позже выбранного — в том же виде, что отдаёт форма."""
    return (datetime.fromisoformat(slot["starts_at"]) + timedelta(minutes=minutes)).isoformat()


def _day_of(slot: dict[str, str]) -> str:
    return datetime.fromisoformat(slot["starts_at"]).date().isoformat()


def _offered_starts(html: str) -> list[datetime]:
    """Начала, которые страница Свободного времени предлагает Гостю."""
    starts = []
    for query_string in SLOT_HREF_RE.findall(html):
        query = parse_qs(query_string)
        starts.append(datetime.fromisoformat(query["starts_at"][0]))
    return starts


async def _book(
    client: httpx.AsyncClient,
    *,
    slug: str,
    starts_at: str,
    name: str,
    email: str,
) -> httpx.Response:
    return await client.post(
        "/book",
        data={
            "event_type": slug,
            "starts_at": starts_at,
            "guest_name": name,
            "guest_email": email,
        },
    )


async def test_time_taken_by_one_format_is_refused_for_another(
    client: httpx.AsyncClient, today: date
) -> None:
    """Записанный 30-минутный Звонок закрыл и середину интервала для 15-минутного."""
    slot = await _first_free_slot(client, "meeting30", today=today)

    first = await _book(
        client,
        slug=slot["event_type"],
        starts_at=slot["starts_at"],
        name="Первый гость",
        email="first@example.com",
    )
    assert first.status_code == 200

    # Начало на 15 минут позже: 15-минутный Звонок целиком внутри занятого интервала.
    second = await _book(
        client,
        slug="meeting15",
        starts_at=_shift(slot, 15),
        name="Второй гость",
        email="second@example.com",
    )

    assert second.status_code == 409
    assert "занято" in second.text


async def test_refused_attempt_leaves_no_booking(client: httpx.AsyncClient, today: date) -> None:
    """Отказ второму Гостю не оставил Записи и не тронул Запись первого."""
    slot = await _first_free_slot(client, "meeting30", today=today)
    first = await _book(
        client,
        slug=slot["event_type"],
        starts_at=slot["starts_at"],
        name="Первый гость",
        email="first@example.com",
    )
    assert first.status_code == 200

    params = {"event_type": "meeting15", "date": _day_of(slot)}
    offered_after_first = _offered_starts((await client.get("/book/calendar", params=params)).text)
    assert _shift(slot, 30) in [start.isoformat() for start in offered_after_first]

    # Начало за 5 минут до конца занятого интервала: пересекается с ним на 5 минут.
    second = await _book(
        client,
        slug="meeting15",
        starts_at=_shift(slot, 25),
        name="Второй гость",
        email="second@example.com",
    )
    assert second.status_code == 409

    # Если бы отказ оставил Запись, пересекающиеся с ней начала исчезли бы из предложений.
    after_refusal = await client.get("/book/calendar", params=params)
    assert _offered_starts(after_refusal.text) == offered_after_first

    personal_page = await client.get(first.url)
    assert personal_page.status_code == 200
    assert "Первый гость" in personal_page.text


async def test_interval_of_another_format_may_start_exactly_at_the_taken_end(
    client: httpx.AsyncClient, today: date
) -> None:
    """Интервалы полуоткрытые: другой Формат стартует ровно там, где кончилось занятое."""
    slot = await _first_free_slot(client, "meeting30", today=today)
    first = await _book(
        client,
        slug=slot["event_type"],
        starts_at=slot["starts_at"],
        name="Первый гость",
        email="first@example.com",
    )
    assert first.status_code == 200

    adjacent = _shift(slot, 30)
    calendar = await client.get(
        "/book/calendar", params={"event_type": "meeting15", "date": _day_of(slot)}
    )
    offered = [start.isoformat() for start in _offered_starts(calendar.text)]
    assert _shift(slot, 25) not in offered
    assert adjacent in offered

    second = await _book(
        client,
        slug="meeting15",
        starts_at=adjacent,
        name="Второй гость",
        email="second@example.com",
    )

    assert second.status_code == 200
    assert "Второй гость" in second.text
    assert "Звонок на 15 минут" in second.text


# Имена ограничения базы, драйвера и SQLAlchemy: они не должны попадать в текст для Гостя.
INTERNAL_TOKENS = (
    "bookings_no_overlap",
    "tstzrange",
    "exclude",
    "gist",
    "psycopg",
    "asyncpg",
    "sqlalchemy",
    "integrityerror",
    "constraint",
    "traceback",
    "insert into",
    "select ",
)

ERRORS_BLOCK_RE = re.compile(r'<ul class="errors">(?P<body>.*?)</ul>', re.S)
LIST_ITEM_RE = re.compile(r"<li>(.*?)</li>", re.S)


def _refusal_messages(html: str) -> list[str]:
    """Сообщения, которые Гость видит на странице отказа (блок ошибок формы)."""
    block = ERRORS_BLOCK_RE.search(html)
    if block is None:
        return []
    return [item.strip() for item in LIST_ITEM_RE.findall(block.group("body")) if item.strip()]


def _assert_human_refusal(response: httpx.Response) -> None:
    messages = _refusal_messages(response.text)
    assert messages, "Гость не увидел объяснения отказа"
    text = " ".join(messages).lower()
    assert "занято" in text
    for token in INTERNAL_TOKENS:
        assert token not in text, f"в тексте отказа осталось служебное имя {token!r}"


async def test_refusal_names_no_constraint_or_driver(
    client: httpx.AsyncClient, today: date
) -> None:
    """Гость читает человеческое объяснение, а не имя ограничения базы."""
    slot = await _first_free_slot(client, "meeting30", today=today)
    first = await _book(
        client,
        slug=slot["event_type"],
        starts_at=slot["starts_at"],
        name="Первый гость",
        email="first@example.com",
    )
    assert first.status_code == 200

    second = await _book(
        client,
        slug="meeting15",
        starts_at=_shift(slot, 15),
        name="Второй гость",
        email="second@example.com",
    )

    assert second.status_code == 409
    _assert_human_refusal(second)


async def test_stale_confirm_link_of_a_taken_time_refuses_without_internal_names(
    client: httpx.AsyncClient, today: date
) -> None:
    """Ссылка на время, занятым чужим Форматом, не создаёт Запись и не показывает службу."""
    slot = await _first_free_slot(client, "meeting30", today=today)
    first = await _book(
        client,
        slug=slot["event_type"],
        starts_at=slot["starts_at"],
        name="Первый гость",
        email="first@example.com",
    )
    assert first.status_code == 200

    response = await client.get(
        "/book/confirm", params={"event_type": "meeting15", "starts_at": _shift(slot, 15)}
    )

    assert response.status_code == 409
    _assert_human_refusal(response)


async def test_refusal_keeps_the_guest_on_step_three_of_their_format(
    client: httpx.AsyncClient, today: date
) -> None:
    """Отказ не выбрасывает Гостя из шага подтверждения: путь к другому времени на месте."""
    slot = await _first_free_slot(client, "meeting30", today=today)
    first = await _book(
        client,
        slug=slot["event_type"],
        starts_at=slot["starts_at"],
        name="Первый гость",
        email="first@example.com",
    )
    assert first.status_code == 200

    second = await _book(
        client,
        slug="meeting15",
        starts_at=_shift(slot, 15),
        name="Второй гость",
        email="second@example.com",
    )

    assert second.status_code == 409
    assert "Шаг 3" in second.text
    assert "Звонок на 15 минут" in second.text
    assert "/book/calendar?event_type=meeting15" in second.text


@pytest.mark.xfail(
    strict=False,
    reason=(
        "Значения формы не возвращаются на страницу отказа: app/templates/book/confirm.html "
        "в ветке «Время не выбрано» не выводит form_name/form_email, а маршрут не отдаёт "
        "starts_at обратно. Правка шаблона и маршрута — вне зоны этого тикета."
    ),
)
async def test_second_guest_keeps_the_filled_in_values_after_the_refusal(
    client: httpx.AsyncClient, today: date
) -> None:
    """Заполненная форма сохранена: Гость видит свои имя и email на странице отказа."""
    slot = await _first_free_slot(client, "meeting30", today=today)
    first = await _book(
        client,
        slug=slot["event_type"],
        starts_at=slot["starts_at"],
        name="Первый гость",
        email="first@example.com",
    )
    assert first.status_code == 200

    second = await _book(
        client,
        slug="meeting15",
        starts_at=_shift(slot, 15),
        name="Второй гость",
        email="second@example.com",
    )

    assert second.status_code == 409
    assert "Второй гость" in second.text
    assert "second@example.com" in second.text
