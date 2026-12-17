from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    data_dir: Path = ROOT / "data"
    database_url: str = ""
    deepseek_api_key: str = ""
    deepseek_base_url: str = ""
    llm_model: str = "deepseek-4.1"
    embedding_model: str = "BAAI/bge-m3"
    log_level: str = "info"
    offline: bool = False
    enable_web_search: bool = False
    bocha_api_key: str = ''
    demo_user: str = ''
    demo_password: str = ''
    model_config = SettingsConfigDict(env_file=(ROOT.parent / ".env", ".env"), extra="ignore")

    @property
    def online(self):
        return bool(self.deepseek_api_key and self.deepseek_base_url and not self.offline)


@lru_cache()
def get_settings() -> Settings:
    return Settings()
