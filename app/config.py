"""Validated environment configuration; secrets have no application defaults."""

from typing import Literal
from urllib.parse import urlsplit

from pydantic import EmailStr, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5432/fastapi_db"
    JWT_SECRET_KEY: SecretStr = Field(min_length=32)
    APP_ENV: Literal["development", "production"] = "development"
    APP_ORIGIN: str = "http://localhost:8000"
    SESSION_COOKIE_SECURE: bool = False
    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = Field(default=1025, ge=1, le=65535)
    SMTP_SECURITY: Literal["none", "starttls", "ssl"] = "none"
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: SecretStr = SecretStr("")
    SMTP_TIMEOUT: float = Field(default=5, gt=0, le=30)
    MAIL_FROM: EmailStr = "noreply@calculator.example"
    RATE_LIMIT_STORAGE_URL: str = "memory://"
    AUTH_RATE_LIMIT: str = "5/minute"
    EMAIL_MINUTE_LIMIT: str = "1/minute"
    EMAIL_HOUR_LIMIT: str = "5/hour"

    @field_validator("APP_ORIGIN")
    @classmethod
    def validate_origin(cls, value: str) -> str:
        parts = urlsplit(value)
        if (
            parts.scheme not in {"http", "https"}
            or not parts.hostname
            or parts.username
            or parts.password
            or parts.path not in {"", "/"}
            or parts.query
            or parts.fragment
        ):
            raise ValueError(
                "APP_ORIGIN must be an HTTP(S) origin without a path or credentials"
            )
        return value.rstrip("/")

    @model_validator(mode="after")
    def production_security(self):
        if self.APP_ENV == "production":
            if not self.SESSION_COOKIE_SECURE or not self.APP_ORIGIN.startswith(
                "https://"
            ):
                raise ValueError("Production requires HTTPS and secure session cookies")
            if self.SMTP_SECURITY == "none":
                raise ValueError("Production requires encrypted SMTP")
        return self


settings = Settings()
