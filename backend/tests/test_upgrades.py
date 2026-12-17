import asyncio
import json

from app import diagnosis as diagnosis_module
from app.rank import parse_rank_filter, rank_to_idx


def test_parse_rank_filter_em_below():
    assert rank_to_idx("EM") == 8
    assert parse_rank_filter("EM以下") == (1, 7)
    assert parse_rank_filter("EM及以下") == (1, 8)
    assert parse_rank_filter("EM以上") == (8, 21)
    assert parse_rank_filter("低职级") == (1, 7)


def test_diagnose_material_intent_fallback(monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("network down")

    monkeypatch.setattr(diagnosis_module, "chat_completion", boom)
    res = asyncio.run(diagnosis_module.diagnose("帮我找免疫力的PPT和海报"))
    assert res["intent"] == "material"
    assert res.get("fallback") is True


def test_diagnose_live_activity_guard(monkeypatch):
    async def fake_chat(messages, json_mode=False, temperature=0.3):
        return json.dumps({
            "intent": "material",
            "core_problems": ["上海线下活动"],
            "strengths": [],
            "hard_filters": {"topic": "上海线下活动"},
        }, ensure_ascii=False)

    monkeypatch.setattr(diagnosis_module, "chat_completion", fake_chat)
    res = asyncio.run(diagnosis_module.diagnose("上海本月有哪些适合新人的线下活动报名？"))
    assert res["intent"] == "material"
    assert res["hard_filters"]["is_live_activity"] is True
