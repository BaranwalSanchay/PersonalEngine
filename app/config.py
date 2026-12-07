"""Environment-backed application configuration."""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "development"
    app_secret_key: str = "replace_me"
    hosted_access_password: str = ""
    database_url: str = "sqlite:///./engine.db"
    default_timezone: str = "Asia/Kolkata"
    enable_reminder_scheduler: bool = True
    enable_recurrence_scheduler: bool = True
    reminder_poll_seconds: int = 30
    reminder_escalate_on_failure: bool = False
    enable_telegram: bool = False
    telegram_bot_token: str = ""
    telegram_allowed_chat_ids: str = ""
    telegram_allowed_user_ids: str = ""
    telegram_reminder_alerts: bool = True
    telegram_notification_chat_id: int | None = None
    telegram_app_base_url: str = ""
    telegram_mode: str = "polling"
    telegram_relay_url: str = ""
    telegram_relay_sync_secret: str = ""
    telegram_relay_poll_seconds: int = 15
    telegram_webhook_url: str = ""
    telegram_webhook_secret: str = ""
    telegram_webhook_listen: str = "127.0.0.1"
    telegram_webhook_port: int = 8768
    enable_google_calendar: bool = False
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://127.0.0.1:8000/calendar/google/callback"
    enable_microsoft_calendar: bool = False
    ms_client_id: str = ""
    ms_client_secret: str = ""
    ms_tenant_id: str = "common"
    ms_redirect_uri: str = "http://localhost:8000/calendar/outlook/callback"
    enable_voice: bool = False
    whisper_model: str = "small"
    enable_ollama: bool = False
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = ""
    enable_web_push: bool = False
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    vapid_subject: str = "mailto:local@example.com"

    @field_validator("telegram_notification_chat_id", mode="before")
    @classmethod
    def optional_telegram_chat(cls, value):
        return None if value == "" else value


@lru_cache
def get_settings() -> Settings:
    return Settings()
