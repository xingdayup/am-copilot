import os
from pathlib import Path
from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    data_dir: Path = Path("/app/data")
    database_url: str = "sqlite:///app/data/am_copilot.sqlite3"
    deepseek_api_key: str
    deepseek_base_url: str
    llm_model: str = "deepseek-4.1"
    embedding_model: str = "BAAI/bge-m3"
    log_level: str = "info"

    class Config:
        env_file = ".env"


@lru_cache()
def get_settings() -> Settings:
    return Settings()
