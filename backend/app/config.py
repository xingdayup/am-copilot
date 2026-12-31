from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Gateway:
    base_url: str
    api_key: str = field(repr=False)
    model: str
    offline: bool

    @property
    def enabled(self) -> bool:
        if self.offline or not (self.api_key and self.base_url and self.model):
            return False
        try:
            url = urlsplit(self.base_url)
            return bool(url.scheme == "https" and url.hostname and url.username is None
                        and not url.query and not url.fragment and url.port != 0
                        and not any(c.isspace() for c in self.base_url))
        except ValueError:
            return False


class Settings(BaseSettings):
    data_dir: Path = ROOT / "data"
    database_url: str = ""
    deepseek_api_key: str = Field("", repr=False)
    deepseek_base_url: str = ""
    llm_api_key: str = Field("", repr=False)
    llm_base_url: str = ""
    llm_model: str = "deepseek-4.1"
    embedding_api_key: str = Field("", repr=False)
    embedding_base_url: str = ""
    embedding_model: str = "BAAI/bge-m3"
    vlm_api_key: str = Field("", repr=False)
    vlm_base_url: str = ""
    vlm_model: str = ""
    rerank_api_key: str = Field("", repr=False)
    rerank_base_url: str = ""
    rerank_model: str = ""
    log_level: str = "info"
    offline: bool = False
    enable_web_search: bool = False
    bocha_api_key: str = Field("", repr=False)
    demo_user: str = ""
    demo_password: str = Field("", repr=False)
    model_config = SettingsConfigDict(env_file=(ROOT.parent / ".env", ".env"), env_file_encoding="utf-8-sig",
                                      extra="ignore", str_strip_whitespace=True, hide_input_in_errors=True)

    def _gateway(self, url: str, key: str, model: str) -> Gateway:
        # Legacy installations shared a single pair. Never fill one missing
        # field from another provider or enable a second service implicitly.
        if not (self.llm_base_url or self.llm_api_key or self.embedding_base_url or self.embedding_api_key):
            url, key = self.deepseek_base_url, self.deepseek_api_key
        return Gateway(url.rstrip("/"), key, model, self.offline)

    @property
    def chat_gateway(self) -> Gateway:
        return self._gateway(self.llm_base_url, self.llm_api_key, self.llm_model)

    @property
    def embedding_gateway(self) -> Gateway:
        return self._gateway(self.embedding_base_url, self.embedding_api_key, self.embedding_model)

    @property
    def vlm_gateway(self) -> Gateway:
        """Optional vision-language model gateway for PPT slide charts & poster parsing."""
        return Gateway(self.vlm_base_url.rstrip("/"), self.vlm_api_key, self.vlm_model, self.offline)

    @property
    def rerank_gateway(self) -> Gateway:
        """Optional dedicated cross-encoder Reranker gateway (inherits chat url/key when omitted)."""
        if not self.rerank_model:
            return Gateway("", "", "", True)
        base_url = (self.rerank_base_url or self.chat_gateway.base_url).rstrip("/")
        api_key = self.rerank_api_key or self.chat_gateway.api_key
        return Gateway(base_url, api_key, self.rerank_model, self.offline)

    @property
    def online(self) -> bool:
        """Chat availability only. Embedding calls have a separate gateway."""
        return self.chat_gateway.enabled


@lru_cache()
def get_settings() -> Settings:
    return Settings()
