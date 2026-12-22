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


def test_retrieve_cases_prefers_model_extracted_topic_over_raw_modifier_noise():
    import asyncio
    import json
    from app.database import get_conn
    from app.prompts import PLAN_PROMPT
    from app.retrieval.archive import retrieve_cases

    with get_conn() as conn:
        conn.execute(
            "INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "CASE000101",
                "小而美读书会实操",
                "领导人姓名：林知夏\n属地：东城群\n城市级别：三线城市\nPF25职级：助理营销经理",
                "林知夏每周组织线下读书会共读，请老伙伴带一位新朋友参加读书会并分享生活感悟。",
                "林知夏",
                json.dumps(["林知夏"]),
                "东城",
                "三线城市",
                "助理营销经理",
                7,
                "am_report",
                "",
                1,
            ),
        )
        conn.execute(
            "INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "CASE000102",
                "营养早餐社群运营红宝书",
                "领导人姓名：周青禾\n属地：西城群\n城市级别：一线城市\nPF25职级：营销经理",
                "营养早餐社群配有配套海报、配套打卡表、配套食谱、配套讲义与配套话术，偶尔也提过一次读书会。",
                "周青禾",
                json.dumps(["周青禾"]),
                "西城",
                "一线城市",
                "营销经理",
                8,
                "am_report",
                "",
                1,
            ),
        )
        conn.commit()

    plan = {
        "intent": "topic",
        "planner": "model+rules",
        "query": "找读书会案例和配套 PPT",
        "core_problems": ["读书会"],
        "strengths": [],
        "hard_filters": {"topic": "读书会", "cross_source": True},
        "terms": [],
    }
    calls = []
    cases, evidence, _, _ = asyncio.run(retrieve_cases(plan, calls))
    assert cases[0]["case_id"] == "CASE000101"
    assert calls[0]["params"]["query"] == "读书会"
    assert "配套" not in calls[0]["params"]["terms"]
    assert all("读书" in e["evidence_quote"] for e in evidence)
    assert "无关的片段" in PLAN_PROMPT


def test_city_tier_filter_matches_range_labels_without_relaxing_tiers():
    from app.retrieval.archive import filters_match

    # Real archive labels use ranges like 二三线城市 / 三四线城市 / 四五线城市
    assert filters_match({"city_tier": "二三线城市"}, {"city_tier": "三线城市"})
    assert filters_match({"city_tier": "三四线城市"}, {"city_tier": "三线城市"})
    assert filters_match({"city_tier": "四五线城市"}, {"city_tier": "五线城市"})
    assert filters_match({"city_tier": "三线城市"}, {"city_tier": "二三线城市"})
    # Must NOT cross into unrelated tiers or confuse 一线 with 新一线
    assert not filters_match({"city_tier": "四五线城市"}, {"city_tier": "三线城市"})
    assert not filters_match({"city_tier": "一线城市"}, {"city_tier": "三线城市"})
    assert not filters_match({"city_tier": "新一线城市"}, {"city_tier": "一线城市"})
    assert not filters_match({"city_tier": "一线城市"}, {"city_tier": "新一线城市"})
    assert filters_match({"city_tier": "新一线城市"}, {"city_tier": "新一线城市"})


