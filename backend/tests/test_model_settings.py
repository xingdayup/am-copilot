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


def test_embedding_model_mismatch_blocks_dense_search_and_writes(monkeypatch):
    from app.database import get_conn, inspect_embedding_status
    from app.ingestion import save_embeddings
    from app.retrieval import dense as dense_module
    from app.retrieval.index import load_hybrid_index, reset_hybrid_index_cache

    with get_conn() as conn:
        conn.executemany(
            "INSERT INTO segments (id, case_id, text, search_text) VALUES (?, ?, ?, ?)",
            [
                (1, "CASE001", "读书会邀约新朋友方法", "CASE001 读书会邀约新朋友方法"),
                (2, "CASE002", "社群打卡运营复盘", "CASE002 社群打卡运营复盘"),
            ],
        )
        conn.commit()
    save_embeddings([1], [[1.0, 0.0]], model="model-a")

    # Reject writing a same-dimension vector from a different model
    with pytest.raises(ValueError, match="model"):
        save_embeddings([2], [[0.0, 1.0]], model="model-b")
    with get_conn() as conn:
        assert conn.execute("SELECT embedding FROM segments WHERE id=2").fetchone()[0] is None

    # Configure active gateway with model-b (different from archive model-a)
    cfg_b = settings(
        embedding_base_url="https://vec.invalid/v1",
        embedding_api_key="vec-secret",
        embedding_model="model-b",
    )
    monkeypatch.setattr(dense_module, "get_settings", lambda: cfg_b)
    called = []

    async def should_not_call(*args, **kwargs):
        called.append(args)
        return [[1.0, 0.0]]

    monkeypatch.setattr(dense_module, "get_embedding", should_not_call)

    with get_conn() as conn:
        info = inspect_embedding_status(conn, cfg_b.embedding_gateway)
        assert info["status"] == "mismatch" and not info["compatible"]
        assert info["stored_model"] == "model-a" and info["configured_model"] == "model-b"

    reset_hybrid_index_cache()
    idx = asyncio.run(load_hybrid_index())
    with pytest.raises(RuntimeError, match="embedding_model_mismatch"):
        asyncio.run(idx.dense.search("读书会邀约", k=2))
    assert not called

    # HybridIndex gracefully degrades to BM25 without failing
    hits = asyncio.run(idx.search("读书会邀约", k=2))
    assert idx.last_degraded is True
    assert hits and hits[0] == 1
    assert not called


def test_legacy_unrecorded_vectors_pause_dense_search_until_rebuilt(monkeypatch):
    from app.database import get_conn, inspect_embedding_status
    from app.ingestion import save_embeddings
    from app.retrieval import dense as dense_module
    from app.retrieval.index import load_hybrid_index, reset_hybrid_index_cache

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO segments (id, case_id, text, search_text, embedding) VALUES (?, ?, ?, ?, ?)",
            (1, "CASE001", "读书会运营", "CASE001 读书会运营", json.dumps([1.0, 0.0])),
        )
        conn.execute(
            "INSERT INTO segments (id, case_id, text, search_text) VALUES (?, ?, ?, ?)",
            (2, "CASE002", "新案例文本", "CASE002 新案例文本"),
        )
        conn.commit()

    cfg = settings(
        embedding_base_url="https://vec.invalid/v1",
        embedding_api_key="vec-secret",
        embedding_model="model-b",
    )
    monkeypatch.setattr(dense_module, "get_settings", lambda: cfg)
    called = []

    async def should_not_call(*args, **kwargs):
        called.append(args)
        return [[1.0, 0.0]]

    monkeypatch.setattr(dense_module, "get_embedding", should_not_call)

    with get_conn() as conn:
        info = inspect_embedding_status(conn, cfg.embedding_gateway)
        assert info["status"] == "unrecorded" and info["stored_dim"] == 2 and not info["compatible"]

    with pytest.raises(ValueError, match="unrecorded"):
        save_embeddings([2], [[0.0, 1.0]], model="model-b")

    reset_hybrid_index_cache()
    idx = asyncio.run(load_hybrid_index())
    with pytest.raises(RuntimeError, match="embedding_model_unrecorded"):
        asyncio.run(idx.dense.search("读书会", k=2))
    assert not called


def test_rebuild_embeddings_is_atomic_and_updates_model(monkeypatch):
    from app import ingestion
    from app.database import get_conn, inspect_embedding_status
    from app.retrieval import dense as dense_module
    from app.retrieval.index import load_hybrid_index, reset_hybrid_index_cache

    with get_conn() as conn:
        conn.executemany(
            "INSERT INTO segments (id, case_id, text, search_text) VALUES (?, ?, ?, ?)",
            [
                (1, "CASE001", "读书会吸引新朋友", "CASE001 读书会吸引新朋友"),
                (2, "CASE002", "营养早餐社群转化", "CASE002 营养早餐社群转化"),
                (3, "CASE003", "线上打卡互动留存", "CASE003 线上打卡互动留存"),
            ],
        )
        conn.commit()
    ingestion.save_embeddings([1, 2, 3], [[1.0, 0.0], [0.0, 1.0], [0.5, 0.5]], model="model-a")

    cfg_b = settings(
        embedding_base_url="https://vec.invalid/v1",
        embedding_api_key="vec-secret",
        embedding_model="model-b",
    )
    monkeypatch.setattr(ingestion, "get_settings", lambda: cfg_b)
    monkeypatch.setattr(dense_module, "get_settings", lambda: cfg_b)

    # Mid-batch failure leaves existing archive completely untouched
    calls = {"n": 0}

    async def fail_on_second(texts, timeout_seconds=30.0):
        calls["n"] += 1
        if calls["n"] == 2:
            raise TimeoutError("gateway timeout")
        return [[0.1, 0.2, 0.3] for _ in texts]

    monkeypatch.setattr(ingestion, "get_embedding", fail_on_second)
    with pytest.raises(TimeoutError):
        asyncio.run(ingestion.rebuild_embeddings(batch_size=2))
    with get_conn() as conn:
        info = inspect_embedding_status(conn, cfg_b.embedding_gateway)
        assert info["status"] == "mismatch" and info["stored_model"] == "model-a" and info["stored_dim"] == 2

    # Full rebuild switches cleanly to 3-dim model-b and refreshes in-memory index
    vectors_by_text = {
        "读书会吸引新朋友": [1.0, 0.0, 0.0],
        "营养早餐社群转化": [0.0, 1.0, 0.0],
        "线上打卡互动留存": [0.0, 0.0, 1.0],
    }

    async def fake_embed(texts, timeout_seconds=30.0):
        return [vectors_by_text.get(t, [0.0, 1.0, 0.0]) for t in texts]

    monkeypatch.setattr(ingestion, "get_embedding", fake_embed)
    monkeypatch.setattr(dense_module, "get_embedding", fake_embed)
    progress_events = []
    result = asyncio.run(
        ingestion.rebuild_embeddings(batch_size=2, on_progress=lambda *a: progress_events.append(a))
    )
    assert result == {"model": "model-b", "dim": 3, "segments": 3, "total_segments": 3}
    assert progress_events == [(1, 2, 2, 3), (2, 2, 3, 3)]

    with get_conn() as conn:
        info = inspect_embedding_status(conn, cfg_b.embedding_gateway)
        assert info["status"] == "matched" and info["stored_model"] == "model-b" and info["stored_dim"] == 3

    idx = asyncio.run(load_hybrid_index())
    assert idx.dense.model == "model-b"
    assert asyncio.run(idx.dense.search("营养早餐社群转化", k=1)) == [2]
    reset_hybrid_index_cache()


def test_prepare_data_reindex_embeddings_with_copy_and_backup(tmp_path, monkeypatch):
    import sqlite3
    from app import ingestion
    from app.database import get_conn, inspect_embedding_status
    from scripts import prepare_data

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO segments (id, case_id, text, search_text) VALUES (?, ?, ?, ?)",
            (1, "CASE001", "读书会吸引新朋友", "CASE001 读书会吸引新朋友"),
        )
        conn.commit()
    ingestion.save_embeddings([1], [[1.0, 0.0]], model="model-a")

    monkeypatch.setenv("OFFLINE", "false")
    monkeypatch.setenv("EMBEDDING_BASE_URL", "https://vec.invalid/v1")
    monkeypatch.setenv("EMBEDDING_API_KEY", "vec-secret")
    monkeypatch.setenv("EMBEDDING_MODEL", "model-b")
    get_settings.cache_clear()

    async def fake_embed(texts, timeout_seconds=30.0):
        return [[0.2, 0.3, 0.4] for _ in texts]

    monkeypatch.setattr(ingestion, "get_embedding", fake_embed)

    # Reindexing a copy leaves original DB intact
    copy_path = tmp_path / "reindexed_copy.sqlite3"
    res_copy = prepare_data.reindex_embeddings(target=copy_path, batch_size=2)
    assert res_copy["model"] == "model-b" and res_copy["dim"] == 3
    with sqlite3.connect(copy_path) as conn:
        assert inspect_embedding_status(conn)["stored_model"] == "model-b"
    with get_conn() as conn:
        assert inspect_embedding_status(conn)["stored_model"] == "model-a"

    # Reindexing in place creates a backup with model-a and updates live DB to model-b
    res_inplace = prepare_data.reindex_embeddings(batch_size=2)
    assert res_inplace["model"] == "model-b" and res_inplace["dim"] == 3
    with get_conn() as conn:
        assert inspect_embedding_status(conn)["stored_model"] == "model-b"
    backups = list(tmp_path.glob("isolated.*.backup.sqlite3"))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as conn:
        assert inspect_embedding_status(conn)["stored_model"] == "model-a"


def test_portable_configure_reports_vector_mismatch(tmp_path, monkeypatch, capsys):
    import os
    import sqlite3
    from app.database import INIT_SQL, set_embedding_meta

    monkeypatch.setattr(os, "environ", os.environ.copy())
    monkeypatch.chdir(tmp_path)
    source = Path(__file__).resolve().parents[2] / "packaging/windows/launch.py"
    launcher = tmp_path / "launch.py"
    launcher.write_bytes(source.read_bytes())

    db_file = tmp_path / "backend" / "data" / "am_copilot.sqlite3"
    db_file.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_file) as conn:
        conn.executescript(INIT_SQL)
        conn.execute(
            "INSERT INTO segments (id, case_id, text, search_text, embedding) VALUES (?, ?, ?, ?, ?)",
            (1, "CASE001", "示例正文", "CASE001 示例正文", json.dumps([0.1, 0.2])),
        )
        set_embedding_meta(conn, "model-a", 2)
        conn.commit()
    before_bytes = db_file.read_bytes()

    (tmp_path / ".env").write_text(
        "OFFLINE=false\n"
        "EMBEDDING_BASE_URL=https://vec.invalid/v1\n"
        "EMBEDDING_API_KEY=vec-secret\n"
        "EMBEDDING_MODEL=model-b\n",
        encoding="utf-8-sig",
    )
    configure = runpy.run_path(str(launcher))["configure"]
    configure()
    out = capsys.readouterr().out
    assert "Vectors: mismatch" in out
    assert "Rebuild-Vectors.cmd" in out
    assert "vec-secret" not in out
    assert db_file.read_bytes() == before_bytes


def test_chat_completion_stream_parses_sse_deltas(monkeypatch):
    cfg = settings(
        llm_base_url="https://chat.invalid/v1/",
        llm_api_key="chat-secret",
        llm_model="chat-v2",
    )
    monkeypatch.setattr(llm_client, "get_settings", lambda: cfg)
    seen = {}

    class FakeResponse:
        def raise_for_status(self):
            return None

        async def aiter_lines(self):
            for line in (
                'data: {"choices":[{"delta":{"content":"你好"}}]}',
                "",
                'data: {"choices":[{"delta":{}}]}',
                'data: {"choices":[{"delta":{"content":"世界"}}]}',
                "data: [DONE]",
            ):
                yield line

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    class FakeClient:
        def __init__(self, **kwargs):
            seen["client_kwargs"] = kwargs

        def stream(self, method, url, headers=None, json=None):
            seen.update(method=method, url=url, headers=headers, json=json)
            return FakeResponse()

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

    monkeypatch.setattr(llm_client.httpx, "AsyncClient", FakeClient)

    async def collect():
        return [d async for d in llm_client.chat_completion_stream([{"role": "user", "content": "hi"}])]

    assert asyncio.run(collect()) == ["你好", "世界"]
    assert seen["url"] == "https://chat.invalid/v1/chat/completions"
    assert seen["json"]["stream"] is True and seen["json"]["model"] == "chat-v2"
    assert seen["headers"]["Authorization"] == "Bearer chat-secret"
