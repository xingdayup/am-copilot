import asyncio
import json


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
    from app.prompts import build_conversational_prompt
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
    assert "无关主题片段" in build_conversational_prompt("topic")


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


def test_near_duplicate_passages_are_deduplicated():
    from app.retrieval.archive import query_terms, read_passages

    row = {
        "id": "CASE000380",
        "title": "《聚焦营养早餐 打通社群生态》案例",
        "leader": "辛星遥",
        "members": ["辛星遥"],
        "intro": "领导人姓名：辛星遥",
        "content": (
            "- 线下借助 BSC 的 inbody 测试，解读数据，从生活方式和一日三餐对标营养素缺失，推广营养早餐\n"
            "线下借助BSC的inbody测试，解读数据，从生活方式和一日三餐对标营养素缺失，推广营养早餐和长客会\n"
            "读书会发展到第三个阶段，开始通过领读员培训和轮流主持扩大前端开口，带动新书友持续留存。\n"
        ),
        "has_full_text": 1,
        "doc_type": "other",
    }
    weights = query_terms("营养早餐 inbody 体测 读书会")
    spans = read_passages(row, "营养早餐 inbody 体测 读书会", weights, limit=2)
    assert len(spans) == 2
    inbody_hits = [s for s in spans if "inbody" in s["evidence_quote"].lower()]
    assert len(inbody_hits) == 1
    assert any("领读员" in s["evidence_quote"] for s in spans)


def test_shortlist_deduplicates_same_leader_same_title():
    from app.database import get_conn
    from app.retrieval.archive import retrieve_cases

    with get_conn() as conn:
        conn.executemany(
            """
            INSERT INTO cases (id, title, intro, content, leader, leaders, city, city_tier, rank_current, rank_idx, doc_type, has_full_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "CASE000501",
                    "《黄色早餐，美花绽放》案例",
                    "版本A：仲若衡通过读书会与早餐打开年轻市场。",
                    "仲若衡用读书会吸引新朋友，安排轻量打卡帮助新人开口。",
                    "仲若衡",
                    '["仲若衡"]',
                    "泉州",
                    "二三线城市",
                    "创办人助理营销经理",
                    7,
                    "abo_report",
                    1,
                ),
                (
                    "CASE000502",
                    "《黄色早餐，美花绽放》",
                    "版本B（简介措辞略不同）：仲若衡通过读书会与早餐打开年轻市场。",
                    "仲若衡用读书会吸引新朋友，安排轻量打卡帮助新人开口。",
                    "仲若衡",
                    '["仲若衡"]',
                    "泉州",
                    "二三线城市",
                    "创办人助理营销经理",
                    7,
                    "other",
                    1,
                ),
                (
                    "CASE000503",
                    "小而美读书会实战复盘",
                    "劳怀瑾聚焦线下读书会吸引新朋友。",
                    "劳怀瑾让老学员轮流领读，解决读书会群里新人只看不说的卡点。",
                    "劳怀瑾",
                    '["劳怀瑾"]',
                    "绵阳",
                    "三四线城市",
                    "营销经理",
                    8,
                    "am_report",
                    1,
                ),
            ],
        )
        conn.commit()

    plan = {
        "intent": "topic",
        "planner": "rules",
        "query": "读书会吸引新朋友",
        "core_problems": ["读书会吸引新朋友"],
        "strengths": [],
        "hard_filters": {},
        "terms": [],
    }
    cases, _, _, _ = asyncio.run(retrieve_cases(plan, []))
    top2_leaders = [c["leader"] for c in cases[:2]]
    assert set(top2_leaders) == {"仲若衡", "劳怀瑾"}


def test_strict_first_and_transparent_soft_relaxation():
    from app.database import get_conn
    from app.retrieval.archive import retrieve_cases

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO cases (id, title, intro, content, leader, leaders, city, city_tier, rank_current, rank_idx, doc_type, has_full_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "CASE000601",
                "线上读书会破冰实战",
                "劳怀瑾在二线城市开展读书会破冰。",
                "在读书会小群里，新人往往只看不说，通过提前一对一破冰和老带新轮流领读，有效吸引新朋友开口互动。",
                "劳怀瑾",
                '["劳怀瑾"]',
                "杭州",
                "二线城市",
                "营销经理",
                8,
                "am_report",
                1,
            ),
        )
        conn.commit()

    # 1. Substantive business problem with zero strict matches -> transparent soft relaxation
    relaxed_plan = {
        "intent": "advise",
        "planner": "rules",
        "query": "明天要辅导一位三线城市、EM 以下的 ABO，想借读书会吸引新朋友，但群里新人只看不说。",
        "core_problems": ["读书会吸引新朋友", "群里新人只看不说"],
        "strengths": [],
        "hard_filters": {"city_tier": "三线城市", "rank": "营销经理以下"},
        "terms": [],
    }
    calls = []
    cases, evidence, note, _ = asyncio.run(retrieve_cases(relaxed_plan, calls))
    assert [c["case_id"] for c in cases] == ["CASE000601"]
    assert cases[0]["filter_relaxed"] is True
    assert "放宽" in note and "三线城市" in note
    assert calls[0].get("filter_relaxed")
    assert evidence

    # 2. Explicit strict-only wording -> MUST NOT relax
    strict_only_plan = dict(relaxed_plan, query="只看三线城市、EM以下的读书会吸引新朋友案例")
    cases_strict, evidence_strict, _, _ = asyncio.run(retrieve_cases(strict_only_plan, []))
    assert cases_strict == [] and evidence_strict == []

    # 3. Pure attribute query (no business topic) -> MUST NOT relax
    pure_attr_plan = {
        "intent": "topic",
        "planner": "rules",
        "query": "三线城市EM以下的案例",
        "core_problems": [],
        "strengths": [],
        "hard_filters": {"city_tier": "三线城市", "rank": "营销经理以下"},
        "terms": [],
    }
    cases_attr, _, _, _ = asyncio.run(retrieve_cases(pure_attr_plan, []))
    assert cases_attr == []


def test_online_rerank_drops_offtopic_and_injects_terms(monkeypatch):
    from app.config import get_settings
    from app.database import get_conn
    from app.generation import _build_conversational_messages
    import app.retrieval.archive as archive_mod

    with get_conn() as conn:
        conn.executemany(
            """
            INSERT INTO cases (id, title, intro, content, leader, leaders, city, city_tier, rank_current, rank_idx, doc_type, has_full_text)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    "CASE000701",
                    "《聚焦营养早餐 打通社群生态》",
                    "辛星遥聚焦营养早餐社群，顺带做读书会引流。",
                    "聚焦营养早餐和inbody体测，中期大量推广营养早餐，读书会只是前期入口。",
                    "辛星遥",
                    '["辛星遥"]',
                    "兰州",
                    "四五线城市",
                    "创办人高级营销主任",
                    6,
                    "other",
                    1,
                ),
                (
                    "CASE000702",
                    "《小而美线下读书会破冰实操》",
                    "劳怀瑾专注读书会共读破冰。",
                    "读书会每次固定 6 人小群，领读员先分享真实故事带动新人开口。",
                    "劳怀瑾",
                    '["劳怀瑾"]',
                    "绵阳",
                    "三四线城市",
                    "营销经理",
                    8,
                    "am_report",
                    1,
                ),
                (
                    "CASE000703",
                    "《21天线上读书会裂变与组长培养》",
                    "农允和专注21天读书会运营。",
                    "21天读书会分为破冰、共读和组长培养三阶段，让骨干接手主持。",
                    "农允和",
                    '["农允和"]',
                    "南宁",
                    "二三线城市",
                    "创办人营销总监",
                    13,
                    "video_qa",
                    1,
                ),
            ],
        )
        conn.commit()

    monkeypatch.setenv("OFFLINE", "false")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_BASE_URL", "https://example.invalid/v1")
    monkeypatch.setenv("RERANK_MODEL", "Qwen/Qwen3-Reranker-0.6B")
    get_settings.cache_clear()

    seen_calls = []

    async def fake_rerank(query, docs, top_n=None, timeout_seconds=10.0):
        seen_calls.append((query, docs))
        scored = []
        for idx, doc in enumerate(docs):
            if "小而美线下读书会" in doc:
                scored.append((idx, 0.99))
            elif "21天线上读书会" in doc:
                scored.append((idx, 0.92))
            else:
                scored.append((idx, 0.002))
        scored.sort(key=lambda x: -x[1])
        return scored

    monkeypatch.setattr(archive_mod, "rerank_documents", fake_rerank)
    try:
        plan = {
            "intent": "topic",
            "planner": "rules",
            "query": "找读书会破冰案例",
            "core_problems": ["读书会破冰"],
            "strengths": [],
            "hard_filters": {},
            "terms": [{"term": "美花", "mode": "context", "meaning": "美好生活之花战略"}],
        }
        calls = []
        cases, evidence, note, _ = asyncio.run(archive_mod.retrieve_cases(plan, calls))
    finally:
        get_settings.cache_clear()

    assert [c["case_id"] for c in cases] == ["CASE000702", "CASE000703"]
    assert calls[0].get("reranked") is True
    assert "CASE000701" in calls[0].get("rerank_dropped", [])
    assert seen_calls and "美好生活之花战略" in seen_calls[0][0]
    assert any("第8/21级" in d for d in seen_calls[0][1])

    # Also verify generation prompt receives terminology + 21-level rank scale + relaxed tag
    meta_map = {c["case_id"]: dict(c, filter_relaxed=True) for c in cases}
    msgs = _build_conversational_messages(
        plan, evidence, [], meta_map,
        user_message=plan["query"], history=None,
        filter_note=note, boundary_notice="", wiki_refs=[],
    )
    user_ctx = msgs[-1]["content"]
    assert "美好生活之花战略" in user_ctx
    assert "第8/21级" in user_ctx
    assert "放宽参考" in user_ctx



