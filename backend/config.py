"""Centralized backend configuration loaded securely from backend/.env."""

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL

BACKEND_DIR = Path(__file__).resolve().parent
ENV_FILE_PATH = BACKEND_DIR / ".env"

PLACEHOLDER_PREFIX = "YOUR_"


def is_placeholder(value: str | None) -> bool:
    """Return True if a secret value is empty or still uses the template placeholder."""
    if not value:
        return True
    stripped = value.strip()
    return not stripped or stripped.startswith(PLACEHOLDER_PREFIX)


class Settings(BaseSettings):
    """Application settings with SecretStr protection for all sensitive credentials."""

    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE_PATH),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    app_name: str = Field(default="CompetitorIQ", alias="APP_NAME")
    app_env: str = Field(default="development", alias="APP_ENV")
    backend_host: str = Field(default="127.0.0.1", alias="BACKEND_HOST")
    backend_port: int = Field(default=8000, alias="BACKEND_PORT")
    frontend_origin: str = Field(default="http://localhost:5173", alias="FRONTEND_ORIGIN")

    # MySQL 8
    mysql_host: str = Field(default="127.0.0.1", alias="MYSQL_HOST")
    mysql_port: int = Field(default=3306, alias="MYSQL_PORT")
    mysql_user: str = Field(default="root", alias="MYSQL_USER")
    mysql_password: SecretStr = Field(default=SecretStr(""), alias="MYSQL_PASSWORD")
    mysql_database: str = Field(default="competitoriq", alias="MYSQL_DATABASE")

    # Groq API
    groq_api_key: SecretStr = Field(default=SecretStr(""), alias="GROQ_API_KEY")
    groq_model: str = Field(default="llama-3.3-70b-versatile", alias="GROQ_MODEL")
    groq_extraction_max_tokens: int = Field(
        default=950, ge=256, le=4096, alias="GROQ_EXTRACTION_MAX_TOKENS"
    )
    groq_max_retries: int = Field(default=3, ge=0, le=10, alias="GROQ_MAX_RETRIES")
    groq_retry_base_seconds: float = Field(
        default=15.0, ge=0.0, le=300.0, alias="GROQ_RETRY_BASE_SECONDS"
    )
    groq_retry_max_seconds: float = Field(
        default=75.0, ge=0.1, le=600.0, alias="GROQ_RETRY_MAX_SECONDS"
    )
    groq_min_request_interval_seconds: float = Field(
        default=45.0, ge=0.0, le=300.0, alias="GROQ_MIN_REQUEST_INTERVAL_SECONDS"
    )

    # Hindsight Cloud
    hindsight_base_url: str = Field(
        default="https://api.hindsight.vectorize.io",
        alias="HINDSIGHT_BASE_URL",
    )
    hindsight_api_key: SecretStr = Field(default=SecretStr(""), alias="HINDSIGHT_API_KEY")
    hindsight_bank_id: str = Field(default="competitoriq-intel", alias="HINDSIGHT_BANK_ID")

    # Scheduler & Automatic Monitoring (Single-Worker)
    monitoring_enabled: bool = Field(default=True, alias="MONITORING_ENABLED")
    monitoring_interval_minutes: int = Field(
        default=60, ge=1, le=10080, alias="MONITORING_INTERVAL_MINUTES"
    )
    monitoring_max_items_to_extract: int = Field(
        default=3, ge=1, le=100, alias="MONITORING_MAX_ITEMS_TO_EXTRACT"
    )
    collection_interval_minutes: int = Field(default=360, alias="COLLECTION_INTERVAL_MINUTES")

    def build_mysql_url(self, include_database: bool = True) -> URL:
        """Build a SQLAlchemy MySQL URL safely escaping credentials."""
        return URL.create(
            drivername="mysql+pymysql",
            username=self.mysql_user,
            password=self.mysql_password.get_secret_value(),
            host=self.mysql_host,
            port=self.mysql_port,
            database=self.mysql_database if include_database else None,
            query={"charset": "utf8mb4"},
        )

    def missing_required_secrets(self) -> List[str]:
        """Return names of required secrets that are missing or still placeholders."""
        missing: List[str] = []
        checks = {
            "MYSQL_PASSWORD": self.mysql_password.get_secret_value(),
            "GROQ_API_KEY": self.groq_api_key.get_secret_value(),
            "HINDSIGHT_API_KEY": self.hindsight_api_key.get_secret_value(),
        }
        for env_name, raw_val in checks.items():
            if is_placeholder(raw_val):
                missing.append(env_name)
        return missing


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
