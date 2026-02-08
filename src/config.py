import os

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    ENV: str
    DEBUG: bool
    DATABASE_URL: str
    SECRET_KEY: str
    LOG_LEVEL: str

    class Config:
        env_file = f".env.{os.getenv('ENV', 'development')}"


settings = Settings()
