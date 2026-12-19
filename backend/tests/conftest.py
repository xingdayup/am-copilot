"""Tests never read a developer's live archives or call configured providers."""
import pytest

from app.config import get_settings
from app.database import init_db


@pytest.fixture(autouse=True)
def isolated_backend(monkeypatch, tmp_path):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", str(tmp_path / "isolated.sqlite3"))
    monkeypatch.setenv("OFFLINE", "true")
    for key in ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "LLM_BASE_URL", "LLM_API_KEY",
                "EMBEDDING_BASE_URL", "EMBEDDING_API_KEY", "BOCHA_API_KEY", "DEMO_USER", "DEMO_PASSWORD"):
        monkeypatch.setenv(key, "")
    get_settings.cache_clear()
    init_db()
    yield
    get_settings.cache_clear()
