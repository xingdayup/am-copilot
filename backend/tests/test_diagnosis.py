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
