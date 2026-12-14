from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "postgresql+psycopg://fleetiq:fleetiq@localhost:5432/fleetiq"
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


settings = Settings()
