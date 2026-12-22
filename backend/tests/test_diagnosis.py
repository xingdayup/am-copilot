import asyncio
import json

import pytest

from app import diagnosis as diagnosis_module


def test_diagnose_person_intent(monkeypatch):
    from app.database import get_conn

    async def no_model(*args, **kwargs):
        pytest.fail("The directory should resolve an exact name without the model.")

    monkeypatch.setattr(diagnosis_module, "chat_completion", no_model)
    with get_conn() as conn:
        conn.execute("INSERT INTO cases(id,leader,leaders,city) VALUES(?,?,?,?)",
                     ("CASE000001", "冀南乔", '["冀南乔"]', ""))
        conn.commit()
    result = asyncio.run(diagnosis_module.diagnose("冀南乔"))
    assert result["intent"] == "person"
    assert result["hard_filters"]["person_name"] == "冀南乔"
    assert asyncio.run(diagnosis_module.diagnose("秦子安"))["intent"] == "vague"


def test_diagnose_fills_missing_keys(monkeypatch):
    async def fake_chat(messages, json_mode=False, temperature=0.3):
        return json.dumps({"intent": "vague"}, ensure_ascii=False)

    monkeypatch.setattr(diagnosis_module, "chat_completion", fake_chat)
    result = asyncio.run(diagnosis_module.diagnose("长客会"))
    assert result["core_problems"] == []
    assert result["strengths"] == []
    assert result["hard_filters"] == {}


def test_basic_greetings_and_short_business_queries_are_not_vague():
    for msg in ("你是谁？", "你好", "你吃了吗", "你能做什么？", "介绍一下你自己"):
        assert asyncio.run(diagnosis_module.diagnose(msg))["intent"] == "chat"
    assert asyncio.run(diagnosis_module.diagnose("钙片方案"))["intent"] == "advise"
    assert asyncio.run(diagnosis_module.diagnose("钙片"))["intent"] != "vague"
    assert asyncio.run(diagnosis_module.diagnose("低职级案例"))["intent"] == "vague"


def test_domain_free_chitchat_classified_by_model(monkeypatch):
    async def fake_chat(messages, json_mode=False, temperature=0.3):
        return json.dumps({"intent": "chat", "core_problems": [], "strengths": [], "hard_filters": {}})

    monkeypatch.setattr(diagnosis_module, "chat_completion", fake_chat)
    res = asyncio.run(diagnosis_module.diagnose("今天周末去哪玩比较好"))
    assert res["intent"] == "chat" and res["core_problems"] == []


def test_structured_followup_rewrites_query_and_inherits_constraints(monkeypatch):
    seen_payloads = []

    async def fake_chat(messages, json_mode=False, temperature=0.3):
        seen_payloads.append(json.loads(messages[-1]["content"]))
        return json.dumps({
            "intent": "advise",
            "is_followup": True,
            "standalone_query": "针对宝妈人群的钙片相关推广方案",
            "core_problems": ["宝妈人群钙片推广方案"],
            "strengths": [],
            "hard_filters": {},
        }, ensure_ascii=False)

    monkeypatch.setattr(diagnosis_module, "chat_completion", fake_chat)
    history = [{
        "role": "user",
        "message": "EM以下领导人怎么做钙片相关的方案",
        "intent": "advise",
        "hard_filters": {"rank": "营销经理以下"},
    }]
    res = asyncio.run(diagnosis_module.diagnose("针对宝妈人群呢？", history=history))
    assert seen_payloads and seen_payloads[0]["recent_history"][0]["filters"] == {"rank": "营销经理以下"}
    assert res["query"] == "针对宝妈人群的钙片相关推广方案"
    assert res["hard_filters"]["rank"] == "营销经理以下"
    assert res["intent"] == "advise"


def test_generic_container_words_gate_vague_vs_substantive():
    from app.prompts import DIAGNOSIS_PROMPT, has_substantive_topic, load_prompt_section

    for container_only in ("社群开营", "我的线上打卡营怎么运营", "群里怎么搞", "低职级社群案例"):
        assert not has_substantive_topic(container_only)
        assert asyncio.run(diagnosis_module.diagnose(container_only))["intent"] == "vague"

    for substantive in ("护胃营开营", "营养早餐社群如何带动互动", "读书会引流"):
        assert has_substantive_topic(substantive)
        assert asyncio.run(diagnosis_module.diagnose(substantive))["intent"] != "vague"

    # Prompt hygiene: no real in-corpus leader names leaked in diagnosis prompt, and scene sections stay scoped.
    for leaked in ("冀南乔", "习映秋", "寇景澄", "扈知行"):
        assert leaked not in DIAGNOSIS_PROMPT
    assert "quote_indices" in load_prompt_section("material")
    assert "quote_indices" not in load_prompt_section("advise")
    assert "contrasts" in load_prompt_section("compare")
    assert "contrasts" not in load_prompt_section("material")
