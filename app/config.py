from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/call_calendar"
    timezone: str = "Europe/Moscow"

    slot_step_minutes: int = 5
    slot_lead_minutes: int = 30
    booking_horizon_days: int = 14

    auto_migrate: bool = True
    debug: bool = False

    # Общая пара Владельца (ADR-0002): пока оба значения не заданы в окружении,
    # раздела Владельца нет — его пути отвечают 404, а не предлагают вход.
    owner_username: str | None = None
    owner_password: str | None = None

    @property
    def owner_pair(self) -> tuple[str, str] | None:
        """Пара логин/пароль Владельца или None, если она не задана в окружении."""
        if self.owner_username and self.owner_password:
            return self.owner_username, self.owner_password
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
