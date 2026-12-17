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
