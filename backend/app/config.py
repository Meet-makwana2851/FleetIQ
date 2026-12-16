from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_INSECURE_JWT_DEFAULTS = {
    "development-only-change-me",
    "local-development-change-this-secret",
    "change-me",
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    environment: str = "development"
    database_url: str = "postgresql+psycopg://fleetiq:fleetiq@localhost:5432/fleetiq"
    migration_database_url: str | None = None
    redis_url: str = "redis://localhost:6379/0"
    celery_always_eager: bool = True
    jwt_secret: str = "development-only-change-me"
    access_token_minutes: int = 30
    upload_dir: str = "./var/uploads"
    s3_endpoint: str | None = None
    s3_bucket: str = "fleetiq-uploads"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    max_upload_mb: int = 25
    rate_limit_enabled: bool = True
    cors_origins: str = "http://localhost:5173"

    @model_validator(mode="after")
    def validate_production_secrets(self) -> "Settings":
        if self.environment.lower() == "production":
            if self.jwt_secret in _INSECURE_JWT_DEFAULTS or len(self.jwt_secret) < 32:
                raise ValueError("JWT_SECRET must be at least 32 characters and non-default in production")
            if "fleetiq:fleetiq@" in self.database_url or "fleetiq_runtime:fleetiq_runtime@" in self.database_url:
                raise ValueError("Default development database credentials cannot be used in production")
        return self


settings = Settings()
