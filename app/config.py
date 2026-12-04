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


@lru_cache
def get_settings() -> Settings:
    return Settings()
