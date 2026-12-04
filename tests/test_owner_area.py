"""Раздел Владельца: вход общей парой и предстоящие Звонки (HTTP-шов, ADR-0002)."""

from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import httpx

SLOT_LINK_RE = re.compile(r'href="(/book/confirm\?[^"]+)"')


async def _free_slot(client: httpx.AsyncClient, slug: str) -> str:
    """Начало первого свободного Свободного времени ближайших дней Окна записи."""
    for offset in range(1, 14):
        day = (date.today() + timedelta(days=offset)).isoformat()
        calendar = await client.get("/book/calendar", params={"event_type": slug, "date": day})
        assert calendar.status_code == 200
        match = SLOT_LINK_RE.search(calendar.text)
        if match:
            return parse_qs(urlparse(match.group(1)).query)["starts_at"][0]
    raise AssertionError("Не нашли свободное время в Окне записи")


async def _book(client: httpx.AsyncClient, slug: str, *, name: str, email: str) -> None:
    response = await client.post(
        "/book",
        data={
            "event_type": slug,
            "starts_at": await _free_slot(client, slug),
            "guest_name": name,
            "guest_email": email,
        },
    )
    assert response.status_code == 200


async def test_owner_area_asks_for_credentials(
    client: httpx.AsyncClient, owner_credentials: tuple[str, str]
) -> None:
    """Без учётных данных — 401 с подсказкой авторизации, а не форма входа и не cookie-сессия."""
    response = await client.get("/owner")

    assert response.status_code == 401
    assert response.headers["www-authenticate"].lower().startswith("basic")
    assert "<form" not in response.text.lower()
    assert "set-cookie" not in response.headers


async def test_wrong_pair_is_refused(
    client: httpx.AsyncClient, owner_credentials: tuple[str, str]
) -> None:
    """Неверная пара — тот же 401; учётных данных Владельца в ответе нет."""
    username, _ = owner_credentials

    response = await client.get("/owner/bookings", auth=httpx.BasicAuth(username, "не-та-пара"))

    assert response.status_code == 401
    assert response.headers["www-authenticate"].lower().startswith("basic")
    assert "set-cookie" not in response.headers
    assert owner_credentials[1] not in response.text


async def test_owner_area_is_absent_without_the_pair(
    client_without_owner_pair: httpx.AsyncClient,
) -> None:
    """Без заданной пары раздела нет: 404 без подсказки входа, даже с учётными данными."""
    anonymous = await client_without_owner_pair.get("/owner")
    stranger = await client_without_owner_pair.get(
        "/owner/bookings", auth=httpx.BasicAuth("кто-то", "что-то")
    )

    assert anonymous.status_code == 404
    assert stranger.status_code == 404
    assert "www-authenticate" not in anonymous.headers
    assert "владелец" not in anonymous.text.lower()


async def test_owner_sees_availability_windows_and_timezone(
    owner_client: httpx.AsyncClient,
) -> None:
    """Рядом со списком Форматов — Окна доступности и часовой пояс: то же, что видит Гость."""
    formats_page = (await owner_client.get("/owner")).text

    assert "пн–пт" in formats_page
    assert "09:00–12:00" in formats_page
    assert "14:00–18:00" in formats_page
    assert "UTC" in formats_page

    bookings_page = (await owner_client.get("/owner/bookings")).text
    assert "пн–пт" in bookings_page
    assert "09:00–12:00" in bookings_page
    assert "UTC" in bookings_page


async def test_owner_sees_the_call_formats(owner_client: httpx.AsyncClient) -> None:
    """В разделе Владельца видно каждый Формат звонка: slug, название, описание, длительность."""
    response = await owner_client.get("/owner")

    assert response.status_code == 200
    page = response.text

    assert "meeting15" in page
    assert "Звонок на 15 минут" in page
    assert "один вопрос" in page
    assert "15 мин" in page

    assert "meeting30" in page
    assert "Звонок на 30 минут" in page
    assert "разобрать тему целиком" in page
    assert "30 мин" in page


async def test_owner_sees_upcoming_calls_with_guest_contacts(
    owner_client: httpx.AsyncClient,
) -> None:
    """В разделе Владельца предстоящий Звонок виден вместе с контактами Гостя."""
    await _book(owner_client, "meeting30", name="Иван Смирнов", email="ivan@example.com")

    response = await owner_client.get("/owner/bookings")

    assert response.status_code == 200
    page = response.text
    assert "Иван Смирнов" in page
    assert "ivan@example.com" in page
    assert "Звонок на 30 минут" in page
    assert "30 мин" in page
