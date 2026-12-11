import asyncio
import json

import pytest

from app import diagnosis as diagnosis_module


class _FakeSettings:
    pass


def test_diagnose_person_intent(monkeypatch):
    async def fake_chat(messages, json_mode=False, temperature=0.3):
        return json.dumps({
            "intent": "person",
            "core_problems": [],
            "strengths": [],
            "hard_filters": {"person_name": "冀南乔"},
        }, ensure_ascii=False)

    monkeypatch.setattr(diagnosis_module, "chat_completion", fake_chat)
    result = asyncio.run(diagnosis_module.diagnose("冀南乔"))
    assert result["intent"] == "person"
    assert result["hard_filters"]["person_name"] == "冀南乔"


def test_diagnose_fills_missing_keys(monkeypatch):
    async def fake_chat(messages, json_mode=False, temperature=0.3):
        return json.dumps({"intent": "vague"}, ensure_ascii=False)

    monkeypatch.setattr(diagnosis_module, "chat_completion", fake_chat)
    result = asyncio.run(diagnosis_module.diagnose("长客会"))
    assert result["core_problems"] == []
    assert result["strengths"] == []
    assert result["hard_filters"] == {}
