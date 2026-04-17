from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


# backend/app/core/config.py から見て backend/.env を指す
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE),
        env_file_encoding="utf-8",
    )

    APP_NAME: str = "Data Analyze SaaS"
    APP_MODE: str = "SaaS"

    DATABASE_URL: str = "postgresql://postgres:postgres@localhost:5433/data_analyze"
    REDIS_URL: str = "redis://localhost:6379/0"

    S3_ENDPOINT: str = "http://localhost:9000"
    S3_BUCKET: str = "data-analyze"
    S3_ACCESS_KEY: str = "minioadmin"
    S3_SECRET_KEY: str = "minioadmin"
    S3_REGION: str = "us-east-1"

    JWT_SECRET: str = "change-this-secret"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # LLM settings: デフォルトを置かず、未設定なら起動時に気づけるようにする
    OPENAI_API_KEY: str
    OPENAI_MODEL_DEFAULT: str = "gpt-4.1-mini"


settings = Settings()
