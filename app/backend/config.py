from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Konfiguration, überschreibbar per Umgebungsvariable oder .env-Datei."""

    model_config = SettingsConfigDict(env_file=".env", env_prefix="WDS_", extra="ignore")

    app_name: str = "Water Display Server"
    database_url: str = "sqlite:///./water_display.db"
    host: str = "0.0.0.0"
    port: int = 8000
    pump_request_ttl_minutes: int = 30
    """Nach dieser Zeit verfällt ein nicht abgeholtes Pumpen-Kommando."""


@lru_cache
def get_settings() -> Settings:
    return Settings()
