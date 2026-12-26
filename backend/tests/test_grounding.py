import json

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
         "city": "东城", "city_tier": "三线城市", "rank_current": "助理营销经理", "has_full_text": True},
        {"case_id": "CASE000002", "title": "跟进读书会", "leader": "秦子安", "members": ["秦子安"],
         "city": "西城", "city_tier": "一线城市", "rank_current": "高级营销经理", "has_full_text": True},
    ]


def _diagnosis(query="读书会如何吸引新成员", intent="topic"):
    return {"intent": intent, "query": query, "core_problems": [], "hard_filters": {}, "terms": []}


def _online(monkeypatch, plan):
    class Online:
        online = True

    async def fake_chat(*args, **kwargs):
        return json.dumps(plan, ensure_ascii=False)

    monkeypatch.setattr(generation, "get_settings", Online)
    monkeypatch.setattr(generation, "chat_completion", fake_chat)


@pytest.mark.asyncio
async def test_grounded_focus_and_tips_are_kept(monkeypatch):
    plan = {
        "selected": [0, 1],
        "focus": {"text": "建议AM引导ABO邀请好友参与绘画体验，再组织读书会。", "evidence": [0]},
        "coaching": [
            {"text": "建议 AM 引导 ABO 邀请好友参与绘画体验，再组织读书会。", "evidence": 0},
            {"text": "建议 AM 引导 ABO 安排班委逐一跟进到场伙伴。", "evidence": 1},
        ],
        "gap": False,
    }
    _online(monkeypatch, plan)
    audit = {}
    answer = await generation.generate_answer(_diagnosis(), _evidence(), [], _meta(), audit=audit)
    assert audit["focus_grounded"] is True and audit["dropped_tips"] == 0
    assert "邀请好友参与绘画体验" in answer and "逐一跟进到场伙伴" in answer
    assert "## 给 AM 的赋能建议" in answer


@pytest.mark.asyncio
async def test_ungrounded_focus_and_tips_fall_back_to_extract(monkeypatch):
    plan = {
        "selected": [0],
        "focus": {"text": "建议AM引导ABO为陌生客户建立月度回访档案。", "evidence": [0]},
        "coaching": [
            {"text": "建议AM引导ABO为陌生客户建立月度回访档案。", "evidence": 0},
            {"text": "建议 AM 引导 ABO 邀请好友参与绘画体验。", "evidence": 9},
            {"text": "建议 AM 引导 ABO 邀请好友参与绘画体验。", "evidence": [0, 1]},
        ],
        "gap": False,
    }
    _online(monkeypatch, plan)
    audit = {}
    answer = await generation.generate_answer(_diagnosis(), _evidence(), [], _meta(), audit=audit)
    assert audit["focus_grounded"] is False and audit["dropped_tips"] == 3
    assert "陌生客户" not in answer and "原档摘录" in answer
    assert "## 给 AM 的赋能建议" not in answer


def test_tip_needs_a_single_evidence_reference():
    evidence = [
        {"case_id": "CASE000003", "leader": "甲", "field": "content", "offset": 0, "side": "",
         "evidence_quote": "甲在活动中鼓励成员分享打卡，形成示范效应。", "has_full_text": True},
        {"case_id": "CASE000004", "leader": "乙", "field": "content", "offset": 0, "side": "",
         "evidence_quote": "乙在实际工作中肩并肩陪跑，陪伴新人一起完成任务。", "has_full_text": True},
    ]
    mixed = "建议 AM 引导 ABO 开展线上打卡陪跑社群。"
    assert generation._validated_tip({"text": mixed, "evidence": 0}, evidence, set(), single_ref=True) == ("", [])
    assert generation._validated_tip({"text": mixed, "evidence": [0, 1]}, evidence, set(), single_ref=True) == ("", [])
    # 旧格式仍受同一字面支撑约束；无依据的文本不保留。
    assert generation._validated_tip("建议 AM 引导 ABO 推广大健康生态。", evidence, set()) == ("", [])
    grounded = "建议 AM 引导 ABO 鼓励成员分享打卡。"
    assert generation._validated_tip({"text": grounded, "evidence": 0}, evidence, set(), single_ref=True)[0] == grounded


@pytest.mark.asyncio
async def test_factual_question_has_no_canned_template_advice():
    experiences = [
        {"case_id": "CASE000005", "leader": "郗嘉树", "field": "content", "offset": 0, "side": "",
         "evidence_quote": "为了帮助市场打开引流的端口，郗嘉树在属地引导下重新启动读书会。",
         "has_full_text": True},
    ]
    meta = [{"case_id": "CASE000005", "title": "重新启动读书会", "leader": "郗嘉树", "members": ["郗嘉树"],
             "city": "泉州", "city_tier": "三线城市", "rank_current": "营销经理", "has_full_text": True}]
    audit = {}
    answer = await generation.generate_answer(
        _diagnosis("在社群引流效能低时，属地AM建议重启哪种活动来打开引流端口？", "advise"),
        experiences, [], meta, audit=audit)
    assert "重新启动读书会" in answer
    assert "试改邀请方式" not in answer and "赋能建议" not in answer
    assert audit["mode"] == "extractive" and audit["dropped_tips"] == 0


@pytest.mark.asyncio
async def test_gap_summary_does_not_use_overbroad_focus(monkeypatch):
    plan = {
        "selected": [0],
        "focus": {"text": "建议AM引导ABO邀请好友参与绘画体验，再组织读书会。", "evidence": [0]},
        "coaching": [],
        "gap": True,
    }
    _online(monkeypatch, plan)
    answer = await generation.generate_answer(_diagnosis(), _evidence(), [], _meta())
    assert answer.splitlines()[0].startswith("> 核心结论：以下是相近档案中的可核实片段")


def test_plan_prompt_keeps_coverage_and_grounding_rules():
    prompt = generation.PLAN_PROMPT
    assert "尽量覆盖各档案中能回答问题的可用证据" in prompt
    assert "不得把不同证据的词语拼成一个新标签" in prompt
    assert "即使覆盖不全面也应为 gap=false" in prompt
    assert "不要放弃其它有依据的建议" in prompt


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
        return "我是 AM Copilot，可以帮你检索一线案例、查找物料并设计辅导方案。"

    monkeypatch.setattr(generation, "get_settings", Online)
    monkeypatch.setattr(generation, "chat_completion", fake_chat)
    audit_online = {}
    online_answer = await generation.generate_answer(
        _diagnosis("你是谁？", "chat"), [], [], [], audit=audit_online
    )
    assert "AM Copilot" in online_answer and audit_online["mode"] == "model_chat"


@pytest.mark.asyncio
async def test_model_tailored_plan_replaces_generic_group_template(monkeypatch):
    from app.coaching import guide_for

    ev = [
        {"case_id": "CASE000010", "leader": "甲", "field": "content", "offset": 0, "side": "",
         "evidence_quote": "甲在社群交流中将钙片与倍力健、维生素搭配推荐，并结合产后和骨骼保养场景切入。",
         "has_full_text": True},
    ]
    meta = [{"case_id": "CASE000010", "title": "钙片搭配方案", "leader": "甲", "members": ["甲"],
             "city": "东城", "city_tier": "二线城市", "rank_current": "营销经理", "has_full_text": True}]
    # Offline fallback should not drag a product plan into the WeChat group-chat template.
    assert "翻看最近的群消息" not in guide_for("帮我做钙片相关的方案", ev).check

    plan = {
        "selected": [0],
        "focus": {"text": "建议AM引导ABO为陌生客户建立月度回访档案。", "evidence": [0]},
        "plan_summary": "现有案例以零星提及钙片为主，建议AM引导ABO从骨骼保养与营养搭配场景切入共创钙片推广方案。",
        "coaching": [
            {"text": "建议AM引导ABO将钙片与倍力健、维生素搭配推荐。", "evidence": 0},
        ],
        "steps": [
            {"title": "明确受众场景", "detail": "建议AM先与ABO梳理重点关注骨骼保养或产后恢复的客户群体，聚焦核心痛点。"},
            {"title": "设计搭配体验", "detail": "建议将钙片与日常营养素组合设计轻体验环节，让客户直观理解搭配逻辑。"},
            {"title": "约定体验回访", "detail": "建议在体验后约定跟进节点，收集客户真实体感与疑问再做针对性调整。"},
        ],
        "opening": "“在你的客户里，最常主动问到补钙或骨骼保养的是哪一类朋友？我们先从他们的日常场景切入。”",
        "review": "下次复盘重点观察客户对钙片搭配方案的主动提问点与持续反馈。",
        "gap": False,
    }
    _online(monkeypatch, plan)
    audit = {}
    answer = await generation.generate_answer(_diagnosis("帮我做钙片相关的方案", "advise"), ev, [], meta, audit=audit)
    assert audit["coaching"] == "model_plan"
    assert answer.splitlines()[0].startswith("> 核心结论：现有案例以零星提及钙片为主")
    assert "明确受众场景" in answer and "设计搭配体验" in answer
    assert "翻看最近的群消息" not in answer and "最常主动问到补钙" in answer


@pytest.mark.asyncio
async def test_tip_allows_single_quotes_and_focus_tolerates_partial_chosen_refs(monkeypatch):
    ev = _evidence() + [
        {"case_id": "CASE000003", "leader": "丙", "field": "intro", "offset": 0, "side": "",
         "evidence_quote": "丙的简介片段，未入选正文。", "has_full_text": False},
    ]
    meta = _meta() + [
        {"case_id": "CASE000003", "title": "仅简介", "leader": "丙", "members": ["丙"],
         "city": "南城", "city_tier": "二线城市", "rank_current": "营销经理", "has_full_text": False},
    ]
    plan = {
        "selected": [0],
        # References both content quote 0 (in chosen) and intro quote 2 (not content)
        "focus": {"text": "建议AM引导ABO通过‘绘画体验’邀请好友参与读书会。", "evidence": [0, 2]},
        "coaching": [
            {"text": "建议AM引导ABO用‘绘画体验’邀请好友并在活动后分享感受。", "evidence": 0},
            {"text": "建议AM对客户说“保证有效”。", "evidence": 0},
        ],
        "gap": False,
    }
    _online(monkeypatch, plan)
    audit = {}
    answer = await generation.generate_answer(_diagnosis(), ev, [], meta, audit=audit)
    assert audit["focus_grounded"] is True
    assert audit["dropped_tips"] == 1
    assert "‘绘画体验’" in answer and "保证有效" not in answer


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

