import pytest
from openpyxl import Workbook
from app.database import get_conn
from app.generation import generate_answer
from app.material_index import build_material_index, index_sections, persist_materials, search_materials
from scripts.source_audit import inspect, load_sources, shortest


def test_workbook_boundaries_and_exact_offsets(tmp_path):
    path = tmp_path / "other.xlsx"
    book = Workbook()
    sheet = book.active
    aid = "2000000000000000001"
    sheet.append(["文章ID", "文章标题", "内容", "附件标题", "type", "link"])
    cells = ["绘画读书会课程，请先签到。", None, "绘画读书会活动准备。"]
    for n, value in enumerate(cells):
        sheet.append([aid, "绘画读书会", value, f"课程{n}", "pdf", f"https://example.org/{n}"])
    book.save(path)
    assert persist_materials(path) == 1
    m = search_materials("绘画读书会")[0]
    assert m["article_id"] == aid
    assert {q["sheet_row"]: q["text"] for q in m["quotes"]} == {2: cells[0], 4: cells[2]}
    with get_conn() as conn:
        body = conn.execute("SELECT content FROM materials").fetchone()[0]
        assert all(body.startswith(q["text"], q["offset"]) for q in m["quotes"])
        index = build_material_index(path)
        index[aid]["content"] += "错位"
        with pytest.raises(ValueError):
            index_sections(conn, index)
        assert conn.execute("SELECT count(*) FROM material_sections WHERE material_id=?", (m["id"],)).fetchone()[0] == 2
    (tmp_path / "case.csv").write_text("key\n", encoding="utf8")
    cases, sources = load_sources(tmp_path)
    row = {"materials": [m], "answer": f"[CMS {aid}]\n原文依据：" + cells[0],
           "trace": {"steps": [{"step": "retrieve", "detail": {"evidence": [], "stop": "evidence_ready"}},
                               {"step": "generate", "detail": {}}]}}
    assert not inspect(row, cases, sources)[1]
    q = m["quotes"][0]
    q["offset"] += 1
    assert "cms_span" in inspect(row, cases, sources)[1]
    q["offset"] -= 1
    q["sheet_row"] = 3
    assert "cms_span" in inspect(row, cases, sources)[1]
    row["answer"] = f"[CMS {aid}]\n原文依据：" + cells[0] + "  " + cells[2]
    assert "bound_quote" in inspect(row, cases, sources)[1]
    with get_conn() as conn:
        conn.execute("DROP TABLE material_sections")
    assert search_materials("绘画读书会")[0]["quotes"] == []


def test_proximity():
    assert shortest("甲乙丙甲乙", ["甲乙", "丙"]) == 3
    assert shortest("甲乙丙甲乙", ["甲乙", "乙"]) == 2
    assert shortest("甲乙丙甲乙", ["丁"]) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("snippet", ["甲乙精华已经上市", "戊己精华的适用肤质另见说明"])
async def test_different_facet_or_product_is_not_proof(monkeypatch, snippet):
    import app.generation as g
    class Online:
        online = True

    async def bad_choice(*args, **kwargs):
        return '{"selected":[0],"gap":false,"quote_indices":{"0":0}}'

    monkeypatch.setattr(g, "get_settings", Online)
    monkeypatch.setattr(g, "chat_completion", bad_choice)
    evidence = dict(material_title="活动记录", article_id="111", quotes=[{"text": snippet}],
                    attachments=[], snippet=snippet, id=1, format_match=True)
    audit = {}
    result = await generate_answer(dict(intent="material", query="甲乙精华适合哪些肤质", hard_filters={}),
                                   [], [evidence], audit=audit)
    assert audit["gap"] and "不足以核实" in result and snippet not in result


@pytest.mark.asyncio
async def test_opening_template_is_labeled():
    evidence = dict(material_title="课程海报", article_id="123", quotes=[], attachments=[], id=1,
                    snippet="", format_match=False, requested_format="ppt", attachment_count=0)
    result = await generate_answer(dict(intent="material", query="课程开场PPT", hard_filters={}), [], [evidence])
    assert "非原课件" in result and "未核实" in result
