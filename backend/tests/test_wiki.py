import asyncio
import json

from fastapi.testclient import TestClient

from app.database import get_conn
from app.knowledge import compile_evidence
from app.main import app
from app.models import ChatRequest
from app.pipeline import run_chat, run_chat_stream
from app.wiki import (
    compile_wiki,
    get_wiki_dir,
    get_wiki_page,
    leader_slug,
    lint_wiki,
    list_wiki_pages,
    match_wiki_pages,
    refresh_wiki_for_case,
)


def _seed_cases():
    with get_conn() as conn:
        rows = [
            (
                "CASE000101",
                "三线读书会引流实操",
                "领导人姓名：林知夏\n属地：东城群\n城市级别：二三线城市\nPF25职级：助理营销经理",
                "林知夏通过邀请老伙伴带一位新朋友参加读书会，引导新人从生活难题聊起，并安排骨干轮流主持避免冷场。",
                "林知夏",
                json.dumps(["林知夏"]),
                "东城",
                "二三线城市",
                "助理营销经理",
                7,
                "am_report",
                "",
                1,
            ),
            (
                "CASE000102",
                "读书会骨干轮值与跟进",
                "领导人姓名：林知夏\n属地：东城群\n城市级别：二三线城市\nPF25职级：助理营销经理",
                "在读书会后，林知夏组织班委逐一跟进到场新朋友并复盘互动不足的问题，提醒避免只讲理论导致新人流失。",
                "林知夏",
                json.dumps(["林知夏"]),
                "东城",
                "二三线城市",
                "助理营销经理",
                7,
                "abo_report",
                "",
                1,
            ),
            (
                "CASE000103",
                "仅有简介的读书会线索",
                "领导人姓名：周青禾\n属地：西城群\n城市级别：一线城市\nPF25职级：营销经理",
                "",
                "周青禾",
                json.dumps(["周青禾"]),
                "西城",
                "一线城市",
                "营销经理",
                8,
                "intro_only",
                "",
                0,
            ),
        ]
        for row in rows:
            conn.execute("INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", row)
        conn.execute(
            "INSERT INTO materials(article_id,title,content,attachments) VALUES(?,?,?,?)",
            (
                "m101",
                "读书会社群配套物料包",
                "包含读书会开场提纲和共读卡片",
                json.dumps([{"type": "attachment", "name": "读书会.pptx", "link": ""}]),
            ),
        )
        compile_evidence(conn)
        conn.commit()


def test_wiki_compile_index_lint_and_incremental_skip():
    _seed_cases()
    res = asyncio.run(compile_wiki(use_llm=False))
    assert "playbook-reading-club" in res["compiled"]
    assert leader_slug("林知夏") in res["compiled"]
    # Intro-only leader must not get an action profile
    assert leader_slug("周青禾") not in res["compiled"]

    wiki_dir = get_wiki_dir()
    assert (wiki_dir / "index.md").exists()
    assert (wiki_dir / "log.md").exists()

    lint = res["lint"]
    assert lint["total_pages"] >= 2
    assert lint["error_count"] == 0
    assert lint["verified_count"] == lint["total_pages"]

    # Second run without changes skips unchanged pages via source_hash
    res2 = asyncio.run(compile_wiki(use_llm=False))
    assert res2["compiled"] == []
    assert set(res2["skipped"]) == set(res["compiled"])

    # Detail lookup hydrates cited cases and resolves internal wikilinks
    page = get_wiki_page("playbook-reading-club")
    assert page is not None
    assert page["status"] == "verified"
    assert any(c["case_id"] == "CASE000101" for c in page["cited_cases"])
    assert "读书会" in page["title"]


def test_wiki_lint_catches_hallucinated_id_intro_only_and_stale():
    _seed_cases()
    asyncio.run(compile_wiki(use_llm=False))
    page_path = get_wiki_dir() / "playbooks" / "playbook-reading-club.md"
    raw = page_path.read_text(encoding="utf-8")
    tampered = raw.replace(
        "## 2. 一线验证的核心打法流派",
        "## 2. 一线验证的核心打法流派\n- 虚假做法 [CASE999999] 与误引仅简介 [CASE000103] 以及 [[不存在的页面]]",
    )
    page_path.write_text(tampered, encoding="utf-8")

    report = lint_wiki(write_back=True)
    pb = next(p for p in report["pages"] if p["id"] == "playbook-reading-club")
    codes = {i["code"] for i in pb["issues"]}
    assert "missing_case_id" in codes
    assert "intro_only_action" in codes
    assert "broken_wikilink" in codes
    assert pb["status"] == "needs_review"

    # Adding a new reading-club case makes the compiled page stale, then refresh fixes it
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO cases VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "CASE000104",
                "新上传读书会案例",
                "领导人姓名：林知夏\n属地：东城群\n城市级别：二三线城市\nPF25职级：助理营销经理",
                "林知夏通过共读打卡与骨干接力主持让读书会持续活跃，每周邀请老伙伴分享一次生活故事。",
                "林知夏",
                json.dumps(["林知夏"]),
                "东城",
                "二三线城市",
                "助理营销经理",
                7,
                "am_report",
                "",
                1,
            ),
        )
        compile_evidence(conn)
        conn.commit()

    stale_report = lint_wiki(write_back=False)
    pb_stale = next(p for p in stale_report["pages"] if p["id"] == "playbook-reading-club")
    assert pb_stale["stale"] is True

    updated = asyncio.run(refresh_wiki_for_case("CASE000104", use_llm=False))
    assert "playbook-reading-club" in updated
    assert leader_slug("林知夏") in updated
    clean_report = lint_wiki(write_back=True)
    assert clean_report["error_count"] == 0
    assert clean_report["stale_count"] == 0


def test_wiki_integrates_with_chat_stream_and_http_api():
    _seed_cases()
    asyncio.run(compile_wiki(use_llm=False))

    # Chat & stream both expose wiki_refs for topic/advise, and keep them empty for chat/vague
    reply = asyncio.run(run_chat(ChatRequest(message="读书会怎么吸引新朋友并带动活跃？")))
    ret_detail = reply.trace["steps"][1]["detail"]
    assert any(w["id"] == "playbook-reading-club" for w in ret_detail["wiki_refs"])

    async def collect_stream():
        events = []
        async for ev, payload in run_chat_stream(ChatRequest(message="读书会怎么吸引新朋友并带动活跃？")):
            events.append((ev, payload))
        return events

    events = asyncio.run(collect_stream())
    done_payload = next(p for e, p in events if e == "done")
    assert any(w["id"] == "playbook-reading-club" for w in done_payload["wiki_refs"])
    assert all("prompt_digest" not in w for w in done_payload["wiki_refs"])

    # Vague / chitchat / live-activity must not attach wiki_refs
    assert match_wiki_pages({"intent": "vague", "query": "社群开营", "hard_filters": {}}) == []
    assert match_wiki_pages({"intent": "chat", "query": "你好", "hard_filters": {}}) == []
    assert match_wiki_pages({"intent": "material", "query": "读书会PPT", "hard_filters": {}}) == []

    # HTTP API contract
    client = TestClient(app)
    listing = client.get("/api/wiki").json()
    assert listing["all_total"] >= 2
    detail = client.get("/api/wiki/playbook-reading-club").json()
    assert detail["id"] == "playbook-reading-club"
    assert detail["status"] == "verified"
    assert client.get("/api/wiki/nonexistent-page").status_code == 404
    lint_res = client.post("/api/wiki/lint").json()
    assert lint_res["error_count"] == 0
    stats = client.get("/api/stats").json()
    assert stats["wiki_pages"] == listing["all_total"]
