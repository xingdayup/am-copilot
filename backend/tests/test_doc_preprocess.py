from pathlib import Path

import pymupdf
from docx import Document as DocxDocument
from openpyxl import Workbook

from app.doc_preprocess import (
    case_row_to_markdown,
    file_to_markdown,
    parse_frontmatter,
    safe_md_filename,
)
from app.md_chunker import chunk_case_markdown, chunk_material_markdown


def test_case_row_to_markdown_and_two_tier_chunking():
    md = case_row_to_markdown({
        "id": "CASE000999",
        "title": "佛山群21天读书会起盘复盘",
        "leader": "林知夏",
        "leaders": ["林知夏"],
        "city": "佛山",
        "city_tier": "二三线城市",
        "rank_current": "营销经理",
        "doc_type": "am_report",
        "article_title": "读书会赋能案例",
        "has_full_text": True,
        "intro": "领导人姓名：林知夏\n属地：佛山群（二三线城市）\nPF25职级：营销经理",
        "content": (
            "第一阶段先从老伙伴熟人圈邀约入手，每周固定一场45分钟的共读破冰活动。"
            "每次共读先聊日常睡眠与营养早餐痛点，再引出书本章节，让新朋友有话可说。\n\n"
            "第二阶段培养3位核心领读员轮值主持，通过企业微信小群做21天打卡复盘，"
            "把沉默新人转化为积极分享者，最终自然衔接线下体测沙龙。"
        ),
    })
    meta, body = parse_frontmatter(md)
    assert meta["track"] == "case"
    assert meta["doc_id"] == "CASE000999"
    assert meta["leader"] == "林知夏"
    assert meta["leaders"] == ["林知夏"]
    assert meta["has_full_text"] is True
    assert "## 简介" in body and "## 正文" in body

    chunked = chunk_case_markdown(md)
    assert len(chunked["segments"]) >= 2
    assert any("[佛山群21天读书会起盘复盘 > 正文]" in s["search_text"] for s in chunked["segments"])
    assert len(chunked["passages"]) >= 2
    assert all(len(p["text"]) <= 155 for p in chunked["passages"])


def test_pdf_docx_xlsx_to_markdown_and_locator_chunking(tmp_path: Path):
    # 1. PDF
    pdf_path = tmp_path / "guide.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text(
        (72, 72),
        "Amway reading club handbook section one. Focus on daily habits, breakfast check-ins, and welcoming new members.",
        fontsize=12,
    )
    doc.save(str(pdf_path))
    doc.close()

    pdf_md, pdf_info = file_to_markdown(
        pdf_path,
        {"track": "material", "article_id": "A1", "asset_name": "读书会指南.pdf", "filename": "guide.pdf"},
    )
    assert not pdf_info["is_scan"]
    assert not pdf_info["empty"]
    assert "### 第 1 页" in pdf_md
    pdf_meta, pdf_chunks = chunk_material_markdown(pdf_md)
    assert pdf_meta["ext"] == "pdf"
    assert pdf_chunks[0][0] == "第 1 页"
    assert "breakfast check-ins" in pdf_chunks[0][1]

    # 2. DOCX (with heading + paragraphs + table)
    docx_path = tmp_path / "script.docx"
    wdoc = DocxDocument()
    wdoc.add_heading("破冰邀约话术", level=1)
    wdoc.add_paragraph("先关心朋友近期的作息与早餐习惯，避免一上来就硬推产品，先建立信任感与共鸣。")
    tbl = wdoc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "场景"
    tbl.cell(0, 1).text = "建议话术"
    tbl.cell(1, 0).text = "新人入群首日"
    tbl.cell(1, 1).text = "欢迎加入21天健康共读，明天早上8点我们一起打卡营养早餐。"
    wdoc.save(str(docx_path))

    docx_md, docx_info = file_to_markdown(
        docx_path,
        {"track": "material", "article_id": "A2", "asset_name": "邀约话术.docx", "filename": "script.docx"},
    )
    assert not docx_info["empty"]
    assert "## 破冰邀约话术" in docx_md
    assert "### 表格 1" in docx_md
    _, docx_chunks = chunk_material_markdown(docx_md)
    assert any("破冰邀约话术" in loc for loc, _ in docx_chunks)
    assert any(loc == "表格 1" for loc, _ in docx_chunks)

    # 3. XLSX (row-intact locators)
    xlsx_path = tmp_path / "scripts.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "文案"
    ws.append(["阶段", "核心话术"])
    ws.append(["第1天破冰", "欢迎来到读书会小群，今天先分享一个你最想改善的生活小习惯吧！"])
    wb.save(str(xlsx_path))

    xlsx_md, xlsx_info = file_to_markdown(
        xlsx_path,
        {"track": "material", "article_id": "A3", "asset_name": "社群话术.xlsx", "filename": "scripts.xlsx"},
    )
    assert not xlsx_info["empty"]
    assert "### 表[文案]" in xlsx_md
    _, xlsx_chunks = chunk_material_markdown(xlsx_md)
    assert xlsx_chunks[0][0] == "表[文案] 第 2 行"
    assert "阶段：第1天破冰" in xlsx_chunks[0][1]


def test_safe_md_filename_sanitizes_windows_chars():
    name = safe_md_filename("CASE000001", '如何做《营养早餐》: 线上/线下*复盘?')
    assert name.startswith("CASE000001_")
    assert name.endswith(".md")
    for ch in '<>:"/\\|?*':
        assert ch not in name
