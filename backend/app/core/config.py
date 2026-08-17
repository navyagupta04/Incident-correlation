"""Application settings powered by pydantic-settings.

Environment variables are loaded from `.env` (if present) and can be
overridden by process-level environment values.
"""

from functools import lru_cache
from urllib.parse import quote_plus

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for ICRE backend.

    Database URL resolution is deterministic:
    - Use `DATABASE_URL` directly when provided.
    - Otherwise build a PostgreSQL URL from `DB_HOST`, `DB_PORT`,
      `DB_USER`, `DB_PASSWORD`, and `DB_NAME`.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = Field(default="ICRE Backend", alias="APP_NAME")
    app_version: str = Field(default="0.1.0", alias="APP_VERSION")
    environment: str = Field(default="development", alias="ENVIRONMENT")
    api_prefix: str = Field(default="", alias="API_PREFIX")
    allowed_origins: str = Field(default="*", alias="ALLOWED_ORIGINS")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    use_ml_correlation: bool = Field(default=True, alias="USE_ML_CORRELATION")
    model_path: str = Field(default="backend/models/correlation_model.pkl", alias="MODEL_PATH")
    model_threshold: float = Field(default=0.93, alias="MODEL_THRESHOLD")
    review_threshold: float = Field(default=0.60, alias="REVIEW_THRESHOLD")
    merge_threshold_access: float = Field(default=0.95, alias="MERGE_THRESHOLD_ACCESS")

    database_enabled: bool = Field(default=False, alias="DATABASE_ENABLED")
    database_url: str | None = Field(default=None, alias="DATABASE_URL")
    db_host: str | None = Field(default=None, alias="DB_HOST")
    db_port: int = Field(default=5432, alias="DB_PORT")
    db_user: str | None = Field(default=None, alias="DB_USER")
    db_password: str | None = Field(default=None, alias="DB_PASSWORD")
    db_name: str | None = Field(default=None, alias="DB_NAME")

    @model_validator(mode="after")
    def resolve_database_url(self) -> "Settings":
        """Resolve `database_url` from explicit URL or PostgreSQL parts."""
        if self.database_url:
            self.database_url = self.database_url.strip()
            return self

        required = {
            "DB_HOST": self.db_host,
            "DB_USER": self.db_user,
            "DB_PASSWORD": self.db_password,
            "DB_NAME": self.db_name,
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            missing_list = ", ".join(missing)
            raise ValueError(
                "DATABASE_URL is not set and PostgreSQL connection parts are missing: "
                f"{missing_list}."
            )

        encoded_username = quote_plus(str(self.db_user))
        encoded_password = quote_plus(str(self.db_password))
        self.database_url = (
            f"postgresql+psycopg2://{encoded_username}:{encoded_password}"
            f"@{self.db_host}:{self.db_port}/{self.db_name}"
        )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached settings object for the current process."""
    return Settings()
