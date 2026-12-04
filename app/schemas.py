from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class BookingForm(BaseModel):
    """Форма подтверждения записи."""

    event_type: str = Field(min_length=1, max_length=32)
    starts_at: str = Field(min_length=10, max_length=40)
    guest_name: str = Field(min_length=2, max_length=120)
    guest_email: EmailStr = Field(max_length=255)
    # Комментарий необязателен: Гость оставляет его по желанию, до 500 знаков.
    guest_comment: str | None = Field(default=None, max_length=500)
