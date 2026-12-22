import asyncio
import json
import sqlite3

import pytest
from openpyxl import Workbook

from app.config import get_settings
from app.database import get_conn, init_db
from app.knowledge import compile_evidence, metadata, terminology
from app.models import ChatRequest
from app.pipeline import run_chat, run_chat_stream
from app.rank import parse_rank_filter, rank_to_idx


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", str(tmp_path / "test.sqlite3"))
    monkeypatch.setenv("OFFLINE", "true")
    get_settings.cache_clear()
    init_db()
    with get_conn() as conn:
        for i, (name, city, tier, rank, intro, body) in enumerate([
            ("林知夏", "东城", "三线", "助理营销经理", "复盘前端引流",
             "通过邀请好友参与绘画体验，引导成员在活动后分享感受，再组织读书会。"),
            ("秦子安", "西城", "一线", "高级营销经理", "留人转化", "组织读书会并安排班委逐一跟进到场伙伴，鼓励大家分享经历。"),
            ("林雨", "南城", "新一线", "营销经理", "借助读书会培养班底和骨干，邀请新人分享。", ""),
        ]):
            cid = f"CASE{i:06d}"
            info = f"姓名：{name}\n属地：{city}群\n城市级别：{tier}城市\nPF25职级：{rank}\n{intro}"
            conn.execute("INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (cid, "社区分享", info, body, name, json.dumps([name]), "", "", "", 0, "am_report", "", int(bool(body))))
        conn.execute("INSERT INTO materials(article_id,title,content,attachments) VALUES('x','绘画读书会','读书会的活动说明与现场示意图',?)",
                     (json.dumps([{"type":"attachment", "link":"https://example.org/a.pptx", "name":"读书会.pptx"}]),))
        conn.execute("INSERT INTO segments(id,case_id,text) VALUES(99,'CASE000002','只有简介')")
        conn.execute("INSERT INTO experiences(case_id,segment_id,evidence_quote) VALUES('CASE000002',99,'只有简介')")
        compile_evidence(conn)
        conn.commit()
    yield tmp_path
    get_settings.cache_clear()


def ask(text, cid=None):
    return asyncio.run(run_chat(ChatRequest(message=text, conversation_id=cid)))


def trace(reply):
    return reply.trace["steps"][1]["detail"]


def test_safe_compile_and_idempotence(data):
    with get_conn() as conn:
        counts = lambda: [conn.execute("SELECT count(*) FROM " + t).fetchone()[0]
                          for t in ("experiences", "segments", "evidence_topics")]
        before = counts()
        assert min(before) > 0
        compile_evidence(conn)
        assert counts() == before
        assert not conn.execute("SELECT 1 FROM experiences WHERE case_id='CASE000002'").fetchone()
        assert not conn.execute("""SELECT 1 FROM experiences e JOIN cases c ON e.case_id=c.id
            WHERE instr(c.content,e.evidence_quote)=0""").fetchone()


def test_profile_boundary():
    row = {"leader": "严秋", "title": "合辑", "intro":
           "领导人姓名：林雨\nPF25职级：营销经理\n属地：东城群\n领导人姓名：严秋\nPF25职级：高级营销总监\n属地：西城群"}
    assert metadata(row) == ("西城", "", "高级营销总监", 14)
    assert rank_to_idx("CAMPUS") is None
    assert parse_rank_filter("高级营销经理以下") == (1, 9)


def test_terminology_scope(data):
    book = Workbook()
    sheet = book.active
    sheet.append(["词", "用途", "解释", "来源", "类别", "审核"])
    sheet.append(["体管", "改写词", "体重管理", "", "", "Y"])
    sheet.append(["EM", "改写词", "营销经理", "", "职级", "Y"])
    sheet.append(["体管群", "黑话", "背景说明", "", "", "Y"])
    sheet.append(["无效", "改写词", "勿用", "", "", "del"])
    book.save(data / "黑话大表.xlsx")
    assert [e["mode"] for e in terminology("体管群无效 DEMO职级")] == ["context"]
    assert {e["meaning"] for e in terminology("EM以下的体管")} == {"营销经理","体重管理"}


def test_person_scoping_and_ambiguity(data):
    r = ask("林知夏怎么引流？")
    assert r.diagnosis.intent == "person"
    assert "CASE000000" in r.answer and "秦子安" not in r.answer
    ambiguous = ask("林老师的案例")
    assert "补充完整姓名" in ambiguous.answer and not trace(ambiguous)["evidence"]
    assert "CASE" not in ask("幽老师的市场有何特色").answer


def test_strict_filter_before_rank_and_clarify(data):
    unclear = ask("低职级案例")
    assert trace(unclear)["calls"] == []
    follow = ask("想看读书会引流", unclear.conversation_id)
    assert [c["case_id"] for c in trace(follow)["calls"][0]["result"]] == ["CASE000000"]
    direct = ask("一线城市读书会案例")
    assert {e["case_id"] for e in trace(direct)["evidence"]} == {"CASE000001"}
    assert trace(ask("三线城市高级营销经理的案例"))["stop"] == "no_match"


def test_compare_missing_side_and_intro(data):
    r = ask("对比林知夏和秦子安的社群经验")
    assert r.diagnosis.intent == "compare"
    assert "CASE000000" in r.answer and "CASE000001" in r.answer
    r = ask("林雨的做法")
    assert "仅简介" in r.answer and "赋能建议" not in r.answer
    assert len(trace(r)["calls"]) == 1


def test_material_cross_source_live_and_empty(data):
    assert trace(ask("本月读书会活动报名"))["calls"] == []
    assert trace(ask("火星勘探案例"))["stop"] == "no_match"
    assert trace(ask("找读书会PPT"))["calls"][0]["tool"] == "search_materials"
    cross = ask("找读书会案例和配套PPT")
    assert "CASE" in cross.answer and "CMS x" in cross.answer
    assert [c["tool"] for c in trace(cross)["calls"]] == [
        "search_cases", "get_case_detail", "search_materials", "get_material_detail"]


def test_tool_failure_and_empty_compare(data, monkeypatch):
    import app.agent_nodes as nodes

    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("test")

    monkeypatch.setattr(nodes, "search_materials", fail)
    reply = ask("读书会海报")
    assert trace(reply)["stop"] == "tool_failure"
    assert "失败" in reply.answer and len(trace(reply)["calls"]) == 1


def test_stream_matches_chat_and_evidence_offsets(data):
    async def collect():
        return [e async for e in run_chat_stream(ChatRequest(message="读书会引流方法"))]
    response = ask("读书会引流方法")
    stream = asyncio.run(collect())
    assert "".join(p["text"] for event, p in stream if event == "token") == response.answer
    assert stream[-1][0] == "done"
    for e in trace(response)["evidence"]:
        with get_conn() as conn:
            row = conn.execute("SELECT * FROM cases WHERE id=?", (e["case_id"],)).fetchone()
        assert row[e["field"]].startswith(e["evidence_quote"], e["offset"])



def test_unsupported_search_does_not_expand_outside(data):
    reply = ask("结合外网和内部案例，看看读书会的做法")
    assert "只检索内部资料" in reply.answer
    assert {c["tool"] for c in trace(reply)["calls"]} == {"search_cases","get_case_detail"}


def test_incremental_ingestion_and_index_refresh(data):
    from app.ingestion import add_case_from_text
    before = ask("找一个攀岩小组的案例")
    assert trace(before)["stop"] == "no_match"
    upload = """攀岩小组活动
领导人姓名：苏颖
属地：江城群
城市级别：二线城市
PF25职级：助理营销经理
苏颖通过组织攀岩小组邀请老成员分享活动经验，帮助新成员更快融入团队。"""
    parsed = asyncio.run(add_case_from_text(upload))
    after = ask("苏颖的攀岩小组怎么做")
    assert parsed["case_id"] in after.answer
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM cases WHERE id=?", (parsed["case_id"],)).fetchone()
    assert (row["city"],row["rank_idx"]) == ("江城",5)


def test_no_results_and_disallowed_facts(data, monkeypatch):
    from app import generation
    assert "未找到" in ask("CASE999999").answer
    monkeypatch.setattr(type(get_settings()), "online", property(lambda self: True))

    async def bad_plan(*args, **kwargs):
        return json.dumps({"selected":[9999,-1,True,0], "focus":"试用率100%", "coaching":["建议增加99名客户"]})

    monkeypatch.setattr(generation, "chat_completion", bad_plan)
    result = ask("林知夏的案例")
    assert "100%" not in result.answer and "99名" not in result.answer
    assert "CASE000000" in result.answer


def test_provider_and_embedding_errors_are_auditable(data, monkeypatch):
    from app import generation
    from app.retrieval.dense import DenseIndex

    async def fail(*args, **kwargs):
        raise TimeoutError()

    monkeypatch.setattr(type(get_settings()), "online", property(lambda self: True))
    monkeypatch.setattr(DenseIndex, "search", fail)
    monkeypatch.setattr(generation, "chat_completion", fail)
    response = ask("社区读书会如何引流")
    assert trace(response)["degraded_bm25"]
    gen = response.trace["steps"][-1]["detail"]
    assert (gen["mode"], gen["reason"]) == ("extractive", "TimeoutError")
    assert "原文依据" in response.answer and "CASE" in response.answer


def test_intro_boundary_when_model_returns_actions(data, monkeypatch):
    from app import generation
    monkeypatch.setattr(type(get_settings()), "online", property(lambda self: True))

    async def fabricated(*args, **kwargs):
        return json.dumps({"selected":[0], "focus":"建议开展陌生拜访", "coaching":["建议增加陌生拜访"]})

    monkeypatch.setattr(generation, "chat_completion", fabricated)
    answer = ask("林雨的做法").answer
    assert "陌生拜访" not in answer and "仅简介" in answer


def test_wrong_tool_trap_and_material_formats(data):
    reply = ask("读书会案例里属地AM建议办什么活动？")
    assert all("material" not in c["tool"] for c in trace(reply)["calls"])
    from app.material_index import search_materials
    assert search_materials("PPT")[0]["format_match"]



def test_multi_topic_coverage_and_unknown_group(data):
    with get_conn() as db:
        db.execute("UPDATE cases SET content=? WHERE id='CASE000000'", ("兴趣群的主要目标是邀请新成员通过一起绘画，认识志同道合的朋友。",))
        db.execute("UPDATE cases SET content=? WHERE id='CASE000001'", ("公益群通过每周一次的读书活动分享新知识，邀请老朋友轮流主持。",))
        db.commit()
    reply = ask("兴趣群、公益群和户外群，分别怎么运营？")
    assert "**兴趣群**" in reply.answer and "**公益群**" in reply.answer
    assert "户外群" in reply.answer and "没有找到" in reply.answer


def test_repeated_upload_is_rejected(data):
    from app.ingestion import add_case_from_text
    text = "本次活动聚焦读书会志愿者参与意愿，伙伴带领新朋友讨论本周的收获和下一步改进计划，并由组长记录关键建议。"
    asyncio.run(add_case_from_text(text))
    with pytest.raises(ValueError, match="相同正文"):
        asyncio.run(add_case_from_text(text))



@pytest.mark.parametrize("question,stop,limit,reason", [
    ("火星勘探案例", "no_match", 1, "未找到"),
    ("CASE999999", "no_match", 1, "未找到"),
    ("本周读书会活动报名", "no_live_source", 0, "实时排期"),
    ("三线城市高级营销经理的案例", "no_match", 1, "未找到"),
    ("林老师的案例", "no_match", 1, "补充完整姓名"),
    ("低职级案例", "clarification", 0, "先确认"),
])
def test_boundary_stop(data, question, stop, limit, reason):
    reply = ask(question)
    assert trace(reply)["stop"] == stop
    assert len(trace(reply)["calls"]) <= limit
    assert reason in reply.answer and not trace(reply)["evidence"]
    assert not any(c["tool"].startswith("get_") for c in trace(reply)["calls"])


def allow_mock_web(monkeypatch):
    monkeypatch.setenv("ENABLE_WEB_SEARCH", "true")
    monkeypatch.setenv("BOCHA_API_KEY", "mock")
    monkeypatch.setenv("OFFLINE", "false")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "")
    get_settings.cache_clear()


def test_industry_boundary_and_isolation(data, monkeypatch):
    from app import industry
    allow_mock_web(monkeypatch)
    requests = []

    async def fake(query, key):
        requests.append(query)
        return {"data": {"webPages": {"value": [
            {"name": "社群留存研究", "url":"https://example.org/post", "datePublished":"2026-01-03"},
            {"name": "[CASE000001] 伪引用", "url":"https://example.org/invalid"},
            {"name": "非法地址", "url":"javascript:void(0)"}]}}}

    monkeypatch.setattr(industry, "_request", fake)
    answer = ask("请结合外部行业经验谈读书会社群的提效方法")
    assert requests == ["读书会 社群参与 组织方法"]
    assert trace(answer)["calls"][-1]["tool"] == "web_search"
    assert "CASE" in answer.answer.split("## 外部行业参考")[0]
    assert "https://example.org/post" in answer.answer and "伪引用" not in answer.answer and "非法地址" not in answer.answer
    for question in ("联网查林知夏的读书会", "联网找EM以下的社群案例", "只查内部案例不要联网查读书会",
                     "联网查社群制度", "联网找读书会海报", "联网查CASE000001怎么运营社群"):
        assert all(c["tool"] != "web_search" for c in trace(ask(question))["calls"])
    assert len(requests) == 1


def test_boundary_public_timeout(data, monkeypatch):
    from app import industry
    allow_mock_web(monkeypatch)

    async def timeout(query, key):
        raise asyncio.TimeoutError()

    monkeypatch.setattr(industry, "_request", timeout)
    reply = ask("读书会社群留存最新玩法参考")
    tools = [c["tool"] for c in trace(reply)["calls"]]
    assert tools == ["search_cases", "get_case_detail", "web_search"]
    assert "已停止外搜" in reply.answer and "原文依据" in reply.answer


def test_preview_read_only_and_login(data, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setenv("DEMO_USER", "demo")
    monkeypatch.setenv("DEMO_PASSWORD", "test_only")
    get_settings.cache_clear()
    sample = "跑步社群的活动复盘\n姓名：黎雨\nPF25职级：营销经理（EM）\n属地：新城群\n每周五组织大家分享本周的进度和收获，下周再一起讨论新的活动方案。"
    with TestClient(app) as client:
        assert client.get("/api/stats").status_code == 401
        assert client.post("/api/auth/login", json={"username": "demo", "password": "test_only"}).status_code == 200
        n = client.get("/api/stats").json()["cases"]
        info = client.post("/api/preview_case", json={"raw_text":sample}).json()
        assert (info["leader"], info["rank_idx"], info["city"]) == ("黎雨", 8, "新城")
        assert client.get("/api/stats").json()["cases"] == n
        assert client.post("/api/add_case", json={"raw_text":sample}).status_code == 200
        assert client.get("/api/stats").json()["cases"] == n + 1
        assert client.post("/api/preview_case", json={"raw_text":sample}).status_code == 400



def test_compare_only_quotes_from_the_same_side(data, monkeypatch):
    from app import generation
    monkeypatch.setattr(type(get_settings()), "online", property(lambda self: True))

    async def contrasting(messages, **kwargs):
        options = json.loads(messages[1]["content"])["evidence"]
        first = next(e for e in options if e["person"] == "林知夏" and "绘画体验" in e["text"])
        second = next(e for e in options if e["person"] == "秦子安" and "逐一跟进" in e["text"])
        return json.dumps({"selected":[first["i"],second["i"]], "focus":"建议 AM 把两人的活动一起举办",
                           "coaching":["建议 AM 将这两种做法合并后推广"],
                           "contrasts":{str(first["i"]):"绘画体验", str(second["i"]):"逐一跟进"}})

    monkeypatch.setattr(generation, "chat_completion", contrasting)
    q = "对比林知夏和秦子安的读书会"
    answer = ask(q).answer
    assert "林知夏侧重“绘画体验”" in answer and "秦子安侧重“逐一跟进”" in answer
    assert "一起举办" not in answer and "合并后推广" not in answer

    async def switched(*args, **kwargs):
        plan = json.loads(await contrasting(*args, **kwargs))
        plan["contrasts"] = dict.fromkeys(plan["contrasts"], "其他案例的动作")
        return json.dumps(plan)

    monkeypatch.setattr(generation, "chat_completion", switched)
    assert "其他案例的动作" not in ask(q).answer


def test_explanation_avoids_joining_causes(data):
    r = ask("读书会成员参与不足的原因")
    assert "当事人确认" in r.answer
    assert len(r.trace["steps"][-1]["detail"]["selected"]) == 1


def test_offline_coaching_keeps_sources_separate(data):
    reply = ask("林知夏如何用读书会邀请新朋友？")
    advice, appendix = reply.answer.split("## 案例原档摘录")
    assert "## 辅导步骤" in advice and "## 可以这样问 ABO" in advice
    assert "## 下次怎么复盘" in advice and "## 可借鉴的做法" in advice
    assert "原文依据" not in advice and "原文依据" in appendix
    assert "CASE000000" in appendix and "CASE000001" not in appendix
    assert "## 辅导步骤" not in ask("林雨的做法").answer
    assert "## 辅导步骤" not in ask("林知夏所属城市").answer


def test_offline_followup_respects_person(data):
    initial = ask("林知夏如何用读书会邀请新朋友？")
    script = ask("给我一段沟通话术", initial.conversation_id)
    assert "## 开场话术" in script.answer and "CASE000000" in script.answer
    assert "CASE000001" not in script.answer
    review = ask("林知夏读书会怎么复盘？")
    assert "## 本次复盘重点" in review.answer


def test_guides_depend_on_scenario(data):
    invite = ask("读书会怎么邀请新朋友？").answer
    engagement = ask("读书会如何带动互动？").answer
    assert "邀请人" in invite and "首次发言" in engagement
    assert "首次发言" not in invite and "## 下次怎么复盘" in engagement


def test_do_not_recommend_incomplete_or_negative_clauses():
    from app.coaching import anchor, transfers
    sample = {"evidence_quote": "在城市群的帮助下，不建议邀请新朋友来参加读书会。"}
    assert not anchor(sample, "如何邀请新朋友参加读书会")
    assert not list(transfers([sample], "如何邀请新朋友参加读书会"))



def test_anchor_stays_in_the_requested_activity():
    from app.coaching import anchor
    span = {"evidence_quote": "线上读书会，从骨干先开始学习，再向伙伴推广；之后再让骨干尝试开播。"}
    assert anchor(span, "读书会如何培养骨干") == "从骨干先开始学习"


def test_inviting_members_to_share_is_engagement():
    from app.coaching import guide_for
    guide = guide_for("提炼案例做法", [{"evidence_quote": "早餐社群邀请老成员分享备餐过程。"}])
    assert "首次发言" in guide.review


def test_anchor_prioritizes_the_requested_action():
    from app.coaching import anchor
    e = {"evidence_quote": "读书会开始时，老伙伴轮流领读，新朋友很少说话。小张邀请每位老伙伴带一位朋友来。"}
    assert anchor(e, "如何用读书会吸引新朋友") == "小张邀请每位老伙伴带一位朋友来"


def test_clarify_card_grounds_in_db_topics_and_stream_matches(data):
    unclear = ask("低职级社群案例")
    assert unclear.diagnosis.intent == "vague"
    assert trace(unclear)["calls"] == []
    gen_detail = unclear.trace["steps"][-1]["detail"]
    card = gen_detail.get("clarify_card")
    assert card and card["title"] == "我先确认一下"
    assert "低职级" in card["preserved"]
    assert any("读书会" in opt["label"] for opt in card["options"])

    # Stream emits matching clarify_card in done event and identical answer text
    async def collect():
        return [e async for e in run_chat_stream(ChatRequest(message="低职级社群案例"))]
    events = asyncio.run(collect())
    done_payload = events[-1][1]
    assert "".join(p["text"] for ev, p in events if ev == "token") == unclear.answer
    assert done_payload["clarify_card"] == card

    # Clicking an option in the same conversation inherits the low-rank constraint cleanly
    chosen_opt = next(opt for opt in card["options"] if "读书会" in opt["label"])
    follow = ask(chosen_opt["query"], unclear.conversation_id)
    assert follow.diagnosis.intent != "vague"
    assert [c["case_id"] for c in trace(follow)["calls"][0]["result"]] == ["CASE000000"]


def test_clarify_card_bare_topic_and_empty_db_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", str(tmp_path / "empty.sqlite3"))
    monkeypatch.setenv("OFFLINE", "true")
    get_settings.cache_clear()
    init_db()
    try:
        bare = ask("长客会")
        bare_card = bare.trace["steps"][-1]["detail"]["clarify_card"]
        assert "长客会" in bare_card["question"]
        assert len(bare_card["options"]) == 3

        # Empty DB: do not fabricate unavailable topics from thin air
        empty = ask("社群开营")
        empty_card = empty.trace["steps"][-1]["detail"]["clarify_card"]
        assert empty.diagnosis.intent == "vague"
        assert not any("读书会" in opt["label"] or "营养早餐" in opt["label"] for opt in empty_card["options"])
    finally:
        get_settings.cache_clear()
