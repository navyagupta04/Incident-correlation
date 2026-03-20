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
    - Use `DATABASE_URL` directly when provided (supports explicit SQLite or
      any other SQLAlchemy URL).
    - Otherwise build a SQL Server URL from `DB_DRIVER`, `DB_SERVER`,
      `DB_DATABASE`, `DB_USERNAME`, `DB_PASSWORD`, and `DB_TRUST_CERT`.
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = Field(default="ICRE Backend", alias="APP_NAME")
    app_version: str = Field(default="0.1.0", alias="APP_VERSION")
    environment: str = Field(default="development", alias="ENVIRONMENT")
    api_prefix: str = Field(default="", alias="API_PREFIX")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    use_ml_correlation: bool = Field(default=True, alias="USE_ML_CORRELATION")
    model_path: str = Field(default="backend/models/correlation_model.pkl", alias="MODEL_PATH")
    model_threshold: float = Field(default=0.75, alias="MODEL_THRESHOLD")

    database_enabled: bool = Field(default=False, alias="DATABASE_ENABLED")
    database_url: str | None = Field(default=None, alias="DATABASE_URL")
    db_driver: str | None = Field(default=None, alias="DB_DRIVER")
    db_server: str | None = Field(default=None, alias="DB_SERVER")
    db_database: str | None = Field(default=None, alias="DB_DATABASE")
    db_username: str | None = Field(default=None, alias="DB_USERNAME")
    db_password: str | None = Field(default=None, alias="DB_PASSWORD")
    db_trust_cert: bool = Field(default=True, alias="DB_TRUST_CERT")

    @model_validator(mode="after")
    def resolve_database_url(self) -> "Settings":
        """Resolve `database_url` from explicit URL or SQL Server parts."""
        if self.database_url:
            self.database_url = self.database_url.strip()
            return self

        required = {
            "DB_DRIVER": self.db_driver,
            "DB_SERVER": self.db_server,
            "DB_DATABASE": self.db_database,
            "DB_USERNAME": self.db_username,
            "DB_PASSWORD": self.db_password,
        }
        missing = [name for name, value in required.items() if not value]
        if missing:
            missing_list = ", ".join(missing)
            raise ValueError(
                "DATABASE_URL is not set and SQL Server connection parts are missing: "
                f"{missing_list}."
            )

        encoded_driver = quote_plus(str(self.db_driver))
        encoded_username = quote_plus(str(self.db_username))
        encoded_password = quote_plus(str(self.db_password))
        trust_cert = "yes" if self.db_trust_cert else "no"
        self.database_url = (
            f"mssql+pyodbc://{encoded_username}:{encoded_password}"
            f"@{self.db_server}/{self.db_database}"
            f"?driver={encoded_driver}&TrustServerCertificate={trust_cert}"
        )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return a cached settings object for the current process."""
    return Settings()
