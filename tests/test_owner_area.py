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
