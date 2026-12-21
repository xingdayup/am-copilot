from app.retrieval.bm25 import BM25Index


def test_bm25_finds_known_case():
    docs = ["冀南乔分享社群四张表", "韶时雨大群小群转化", "深圳群营养早餐"]
    idx = BM25Index(docs)
    assert idx.search("冀南乔 四张表", k=3)[0] == 0


def test_bm25_empty_query_returns_zero_scores():
    idx = BM25Index(["a b c"])
    result = idx.search("毫不相关的词", k=3)
    assert result == [0]  # only doc, zero score


def test_normalize_leader_field_strips_noise():
    from app.normalize import normalize_leader_field

    assert normalize_leader_field("邵嘉禾（女）宰远舟（男）") == ["邵嘉禾", "宰远舟"]
    assert normalize_leader_field("领导人访谈9冀南乔、栾思齐") == ["冀南乔", "栾思齐"]
    assert normalize_leader_field("") == []


def test_scoped_dense_search_respects_allowed_ids(monkeypatch):
    import asyncio
    import numpy as np
    from app.retrieval import dense as dense_module

    calls = []

    async def fake_embed(texts, timeout_seconds=12.0):
        calls.append(texts)
        return [[1.0, 0.0]]

    monkeypatch.setattr(dense_module, "get_embedding", fake_embed)
    idx = dense_module.DenseIndex([10, 20, 30], np.array([[1.0, 0.0], [0.9, 0.1], [0.0, 1.0]]))

    # Restricting to {20, 30} excludes segment 10 even though it has the highest raw cosine score
    assert asyncio.run(idx.search("测试", k=2, allowed_ids={20, 30})) == [20, 30]
    assert len(calls) == 1

    # Empty intersection skips embedding call entirely
    assert asyncio.run(idx.search("测试", k=2, allowed_ids={999})) == []
    assert len(calls) == 1
