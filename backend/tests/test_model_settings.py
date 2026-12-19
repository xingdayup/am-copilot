"""Model routing tests use dummy credentials and an in-memory HTTPS opener."""
import asyncio
import io
import json
import runpy
from pathlib import Path
from unittest.mock import Mock

import pytest

from app import llm_client
from app.config import Settings, get_settings


def settings(**kwargs):
    return Settings(_env_file=None, offline=False, **kwargs)


def test_independent_requests(monkeypatch):
    cfg = settings(llm_base_url="https://chat.invalid/v1/", llm_api_key="chat-secret", llm_model="chat-v2",
                   embedding_base_url="https://vec.invalid/api", embedding_api_key="vec-secret",
                   embedding_model="vector-v2")
    monkeypatch.setattr(llm_client, "get_settings", lambda: cfg)
    opener = Mock()
    opener.open.side_effect = [
        io.BytesIO(b'{"choices":[{"message":{"content":"ok"}}]}'),
        io.BytesIO(b'{"data":[{"index":0,"embedding":[0.5]}]}'),
    ]
    monkeypatch.setattr(llm_client, "build_opener", lambda *args: opener)
    assert asyncio.run(llm_client.chat_completion([])) == "ok"
    assert asyncio.run(llm_client.get_embedding(["sample"])) == [[0.5]]
    requests = [call.args[0] for call in opener.open.call_args_list]
    assert [(r.full_url, r.get_header("Authorization"), json.loads(r.data)["model"]) for r in requests] == [
        ("https://chat.invalid/v1/chat/completions", "Bearer chat-secret", "chat-v2"),
        ("https://vec.invalid/api/embeddings", "Bearer vec-secret", "vector-v2"),
    ]
    assert "secret" not in repr((cfg, cfg.chat_gateway, cfg.embedding_gateway))


def test_legacy_pair_is_never_mixed_with_new_settings():
    legacy = dict(deepseek_base_url="https://old.invalid", deepseek_api_key="legacy")
    old = settings(**legacy)
    assert old.online and old.embedding_gateway.enabled
    assert old.chat_gateway.api_key == old.embedding_gateway.api_key == "legacy"
    incomplete = settings(**legacy, llm_base_url="https://new.invalid", embedding_api_key="separate")
    assert not incomplete.online and not incomplete.embedding_gateway.enabled
    chat = settings(**legacy, llm_base_url="https://new.invalid", llm_api_key="new")
    assert chat.online and not chat.embedding_gateway.enabled
    vector = settings(**legacy, embedding_base_url="https://vec.invalid", embedding_api_key="vec")
    assert vector.embedding_gateway.enabled and not vector.online


@pytest.mark.parametrize("url", ["", "http://bad.invalid", "https://user@bad.invalid",
                                 "https://bad.invalid?a=1", "https://bad.invalid:xyz", "https://["])
def test_invalid_addresses_disable_only_one_service(url):
    cfg = settings(llm_base_url=url, llm_api_key="test", embedding_base_url="https://ok.invalid",
                   embedding_api_key="vector")
    assert not cfg.online and cfg.embedding_gateway.enabled


def test_offline_prevents_both_requests(monkeypatch):
    cfg = Settings(_env_file=None, offline=True, llm_api_key="one", llm_base_url="https://chat.invalid",
                   embedding_base_url="https://vec.invalid", embedding_api_key="two")
    monkeypatch.setattr(llm_client, "get_settings", lambda: cfg)
    opener = Mock()
    monkeypatch.setattr(llm_client, "build_opener", opener)
    for task in (llm_client.chat_completion([]), llm_client.get_embedding(["text"])):
        with pytest.raises(RuntimeError, match="model_offline"):
            asyncio.run(task)
    opener.assert_not_called()


def test_portable_uses_only_local_config(tmp_path, monkeypatch, capsys):
    import os
    monkeypatch.setattr(os, "environ", os.environ.copy())
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("LLM_BASE_URL", "https://ambient.invalid")
    monkeypatch.setenv("LLM_API_KEY", "ambient-secret")
    monkeypatch.setenv("DEMO_USER", "ambient")
    monkeypatch.setenv("DEMO_PASSWORD", "ambient-secret")
    source = Path(__file__).resolve().parents[2] / "packaging/windows/launch.py"
    launcher = tmp_path / "launch.py"
    launcher.write_bytes(source.read_bytes())
    configure = runpy.run_path(str(launcher))["configure"]
    configure()
    assert not get_settings().online and not get_settings().embedding_gateway.enabled
    assert not get_settings().demo_user and not get_settings().demo_password
    (tmp_path / ".env").write_text(
        "LLM_API_KEY=file-secret\nLLM_BASE_URL=https://chat.invalid/v1\nLLM_MODEL=sample\n"
        "DEMO_USER=sample\nDEMO_PASSWORD=test-secret\n"
        "ENABLE_WEB_SEARCH=true\nBOCHA_API_KEY=web-secret\n", encoding="utf-8-sig")
    configure()
    cfg = get_settings()
    assert cfg.online and cfg.chat_gateway.api_key == "file-secret" and not cfg.embedding_gateway.enabled
    assert not cfg.enable_web_search
    assert cfg.demo_user == "sample" and cfg.demo_password == "test-secret"
    configure(True)
    assert not get_settings().online
    assert get_settings().demo_user == "sample"
    assert "secret" not in capsys.readouterr().out


def test_incompatible_vectors_leave_existing_database_usable():
    from app.database import get_conn
    from app.ingestion import save_embeddings
    with get_conn() as conn:
        conn.executemany("INSERT INTO segments (id) VALUES (?)", [(1,), (2,)])
        conn.commit()
    save_embeddings([1], [[0.1, 0.2]])
    with pytest.raises(ValueError, match="dimensions"):
        save_embeddings([2], [[0.5]])
    with get_conn() as conn:
        assert conn.execute("SELECT embedding FROM segments WHERE id=2").fetchone()[0] is None
    save_embeddings([2], [[0.3, 0.4]])
