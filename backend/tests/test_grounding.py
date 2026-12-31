"""Tests for conversational generation grounding, citation whitelist, streaming, and offline fallback."""
import pytest

from app import generation, knowledge


def _evidence():
    return [
        {"case_id": "CASE000001", "leader": "林知夏", "field": "content", "offset": 0, "side": "",
         "evidence_quote": "林知夏通过邀请好友参与绘画体验，引导成员在活动后分享感受，再组织读书会。",
         "has_full_text": True},
        {"case_id": "CASE000002", "leader": "秦子安", "field": "content", "offset": 0, "side": "",
         "evidence_quote": "秦子安组织读书会并安排班委逐一跟进到场伙伴，鼓励大家分享经历。",
         "has_full_text": True},
    ]


def _meta():
    return [
        {"case_id": "CASE000001", "title": "绘画读书会", "leader": "林知夏", "members": ["林知夏"],
         "city": "东城", "city_tier": "三线城市", "rank_current": "助理营销经理", "rank_idx": 5, "has_full_text": True},
        {"case_id": "CASE000002", "title": "跟进读书会", "leader": "秦子安", "members": ["秦子安"],
         "city": "西城", "city_tier": "一线城市", "rank_current": "高级营销经理", "rank_idx": 10, "has_full_text": True},
    ]


def _diagnosis(query="读书会如何吸引新成员", intent="topic"):
    return {"intent": intent, "query": query, "core_problems": [], "hard_filters": {}, "terms": []}


def test_long_line_is_split_on_sentence_boundary():
    line = (
        "在专业力方面，一方面公司主办的大健康践行者项目持续赋能伙伴，在这个基础上领导人结合主题需求持续打磨，形成了自己的一套打法。"
        "在每一个解决方案群的课程都有三部曲，课前要对课程内容进行精心的设计，从观念到危机再到方案都需要反复打磨；"
        "课中就是在分享时双人协作，语音加文字的分享方式便于不同需求的人学习；"
        "课后要进行复盘打分，领导人及时给予讲师激励和指导，并结合身边的案例重新组合课程素材。"
        "领导人通过做课程锻炼团队，教会用内容运营社群的思路。"
    )
    spans = list(knowledge.passages(line, "content"))
    assert spans and all(line.startswith(chunk, offset) for offset, chunk in spans)
    assert any("课后要进行复盘打分" in chunk for offset, chunk in spans)
    assert any("课前" in chunk for offset, chunk in spans)
    assert "".join(chunk for offset, chunk in spans).strip() == line.strip()
    assert all(chunk.endswith(("。", "；", "！", "？")) for offset, chunk in spans)


@pytest.mark.asyncio
async def test_chat_intent_uses_model_online_and_intro_offline(monkeypatch):
    audit_offline = {}
    offline_answer = await generation.generate_answer(
        _diagnosis("你是谁？", "chat"), [], [], [], audit=audit_offline
    )
    assert "AM Copilot" in offline_answer and audit_offline["mode"] == "rules"

    class Online:
        online = True

    async def fake_chat(*args, **kwargs):
        return "我是 AM Copilot，可以帮你检索一线案例、查找官方物料并设计辅导方案。"

    monkeypatch.setattr(generation, "get_settings", Online)
    monkeypatch.setattr(generation, "chat_completion", fake_chat)
    audit_online = {}
    online_answer = await generation.generate_answer(
        _diagnosis("你是谁？", "chat"), [], [], [], audit=audit_online
    )
    assert "AM Copilot" in online_answer and audit_online["mode"] == "model_chat"


@pytest.mark.asyncio
async def test_offline_fallback_respects_intro_only_and_verbatim_quotes():
    intro_only = [
        {"case_id": "CASE000003", "leader": "林雨", "field": "intro", "offset": 0, "side": "",
         "evidence_quote": "林雨借助读书会培养班底和骨干。", "has_full_text": False},
    ]
    meta = [
        {"case_id": "CASE000003", "title": "仅有简介", "leader": "林雨", "members": ["林雨"],
         "city": "南城", "city_tier": "新一线城市", "rank_current": "营销经理", "has_full_text": False},
    ]
    audit = {}
    answer = await generation.generate_answer(_diagnosis("林雨的做法", "person"), intro_only, [], meta, audit=audit)
    assert "仅简介" in answer and "CASE000003" in answer and "原文依据：" in answer
    assert audit["mode"] == "extractive"


@pytest.mark.asyncio
async def test_chat_intent_streams_deltas_incrementally_and_falls_back_cleanly(monkeypatch):
    class Online:
        online = True

    async def fake_stream(messages, temperature=0.3):
        for chunk in ("你好，", "我是 ", "AM Copilot。"):
            yield chunk

    monkeypatch.setattr(generation, "get_settings", Online)
    monkeypatch.setattr(generation, "chat_completion_stream", fake_stream)
    audit = {}
    chunks = [
        delta async for delta in generation.generate_answer_stream(
            _diagnosis("你好", "chat"), [], [], [], audit=audit
        )
    ]
    assert chunks == ["你好，", "我是 ", "AM Copilot。"]
    assert audit["mode"] == "model_chat"

    async def broken_stream(messages, temperature=0.3):
        raise TimeoutError("stream timeout")
        yield ""

    async def broken_chat(*args, **kwargs):
        raise TimeoutError("chat timeout")

    monkeypatch.setattr(generation, "chat_completion_stream", broken_stream)
    monkeypatch.setattr(generation, "chat_completion", broken_chat)
    fallback_audit = {}
    fallback_text = "".join([
        delta async for delta in generation.generate_answer_stream(
            _diagnosis("你好", "chat"), [], [], [], audit=fallback_audit
        )
    ])
    assert "AM Copilot" in fallback_text and fallback_audit["mode"] == "rules"


@pytest.mark.asyncio
async def test_conversational_streaming_preserves_valid_cites_and_strips_fake_ids(monkeypatch):
    class Online:
        online = True

    seen_messages = []

    async def fake_stream(messages, temperature=0.45):
        seen_messages.extend(messages)
        for chunk in (
            "关于读书会拉新，一线有个很实用的做法：",
            "先邀请老伙伴带朋友体验绘画再聊读书会 [CASE",
            "000001]，同时安排班委跟进 [CASE999999]。\n\n",
            "你可以先问问 ABO 最近一次邀请卡在哪一步？",
        ):
            yield chunk

    monkeypatch.setattr(generation, "get_settings", Online)
    monkeypatch.setattr(generation, "chat_completion_stream", fake_stream)
    audit = {}
    history = [{"message": "我在看三线城市案例", "answer": "好的，我们可以结合三线市场情况来看。"}]
    wiki_refs = [{"id": "playbook-reading-club", "title": "读书会社群运营方法论", "summary": "共读引流", "prompt_digest": "流派 1：熟人带新"}]

    chunks = [
        delta async for delta in generation.generate_answer_stream(
            _diagnosis("读书会怎么吸引新朋友？", "advise"),
            _evidence(),
            [],
            _meta(),
            user_message="读书会怎么吸引新朋友？",
            history=history,
            wiki_refs=wiki_refs,
            audit=audit,
        )
    ]
    full = "".join(chunks)
    assert len(chunks) >= 2
    assert "[CASE000001]" in full
    assert "CASE999999" not in full
    assert audit["mode"] == "model_conversational"
    assert audit["coaching"] == "conversational"
    assert [s["case_id"] for s in audit["selected"]] == ["CASE000001"]
    assert audit["wiki_ids"] == ["playbook-reading-club"]
    assert any(m["role"] == "assistant" and "三线市场" in m["content"] for m in seen_messages)
    assert "方法论百科参考" in seen_messages[-1]["content"]
