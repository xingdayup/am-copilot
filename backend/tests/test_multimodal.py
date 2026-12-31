import io
from fastapi.testclient import TestClient
from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from app import multimodal
from app.main import app


def _make_png(width: int = 320, height: int = 200, color=(44, 84, 156)) -> bytes:
    img = Image.new("RGB", (width, height), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_sample_pptx() -> bytes:
    prs = Presentation()
    blank_layout = prs.slide_layouts[1]

    # Slide 1: Title, bullets, speaker notes, and 1 content image + 1 tiny icon (should be skipped)
    s1 = prs.slides.add_slide(blank_layout)
    s1.shapes.title.text = "佛山群读书会21天起盘复盘"
    s1.placeholders[1].text = "领导人姓名：林知夏\n属地：佛山群（二三线城市）\nPF25职级：营销经理"
    s1.notes_slide.notes_text_frame.text = "核心演练话术：每次请老伙伴带一位新朋友，先聊生活问题再共读。"
    s1.shapes.add_picture(io.BytesIO(_make_png(360, 220, (44, 84, 156))), Inches(1), Inches(3.5), width=Inches(2.5))
    s1.shapes.add_picture(io.BytesIO(_make_png(48, 48, (200, 200, 200))), Inches(0.2), Inches(0.2), width=Inches(0.4))

    # Slide 2: Table + duplicate of Slide 1 image (should be deduplicated!) + new image
    s2 = prs.slides.add_slide(prs.slide_layouts[5])
    s2.shapes.title.text = "阶段动作与复盘数据"
    tbl_shape = s2.shapes.add_table(3, 2, Inches(0.5), Inches(1.4), Inches(6), Inches(1.8))
    tbl = tbl_shape.table
    tbl.cell(0, 0).text = "阶段"
    tbl.cell(0, 1).text = "核心动作"
    tbl.cell(1, 0).text = "第1周"
    tbl.cell(1, 1).text = "熟人邀约与提问破冰"
    tbl.cell(2, 0).text = "第2周"
    tbl.cell(2, 1).text = "骨干轮值领读与小群跟进"
    s2.shapes.add_picture(io.BytesIO(_make_png(360, 220, (44, 84, 156))), Inches(7), Inches(1.5), width=Inches(2))
    s2.shapes.add_picture(io.BytesIO(_make_png(400, 260, (35, 116, 81))), Inches(7), Inches(4.0), width=Inches(2))

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def test_parse_pptx_and_attach_media_end_to_end(monkeypatch):
    async def fake_analyze(image_bytes, mime_type, prompt, *, context_hint=""):
        return f"视觉识别要点：{context_hint[:24]}（四步起盘流程图）", True

    monkeypatch.setattr(multimodal, "_analyze_image", fake_analyze)

    client = TestClient(app)
    pptx_bytes = _make_sample_pptx()
    resp = client.post(
        "/api/parse_case_file",
        files={"file": ("读书会起盘复盘.pptx", pptx_bytes, "application/vnd.openxmlformats-officedocument.presentationml.presentation")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["file_kind"] == "pptx"
    assert data["stats"]["slide_count"] == 2
    assert data["stats"]["table_count"] == 1
    # Tiny 48x48 icon skipped + duplicate image deduplicated -> exactly 2 distinct images!
    assert data["stats"]["image_count"] == 2
    assert data["stats"]["vlm_parsed_count"] == 2
    assert "[第1页]" in data["raw_text"]
    assert "[演讲者备注]" in data["raw_text"]
    assert "| 阶段 | 核心动作 |" in data["raw_text"]
    assert "[第1页配图解析]" in data["raw_text"]
    assert data["media_token"]

    # Staging preview image is served cleanly
    prev_resp = client.get(data["images"][0]["preview_url"])
    assert prev_resp.status_code == 200
    assert prev_resp.headers["content-type"].startswith("image/")

    # Preview & save case with media_token
    preview = client.post("/api/preview_case", json={"raw_text": data["raw_text"]})
    assert preview.status_code == 200

    saved = client.post("/api/add_case", json={"raw_text": data["raw_text"], "media_token": data["media_token"]})
    assert saved.status_code == 200, saved.text
    case_id = saved.json()["case_id"]
    assert saved.json()["parsed"]["media_count"] == 2

    # Case detail includes permanent media list and image endpoint serves them
    detail = client.get(f"/api/cases/{case_id}")
    assert detail.status_code == 200
    detail_json = detail.json()
    assert detail_json["doc_type"] == "ppt"
    assert len(detail_json["media"]) == 2
    img_resp = client.get(detail_json["media"][0]["url"])
    assert img_resp.status_code == 200
    assert img_resp.headers["content-type"].startswith("image/")


def test_parse_poster_image_offline_fallback():
    client = TestClient(app)
    png_bytes = _make_png(640, 960, (28, 59, 115))
    resp = client.post(
        "/api/parse_case_file",
        files={"file": ("营养早餐打卡招募海报.png", png_bytes, "image/png")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["file_kind"] == "image"
    assert data["stats"]["image_count"] == 1
    assert data["stats"]["vlm_parsed_count"] == 0
    assert "营养早餐打卡招募海报" in data["raw_text"]
    assert data["media_token"]
    assert client.get(data["images"][0]["preview_url"]).status_code == 200


def test_media_path_traversal_blocked():
    client = TestClient(app)
    assert client.get("/api/cases/CASE000001/media/..%2Fsecret.txt").status_code in (400, 404)
    assert client.get("/api/media/staging/badtoken/evil.png").status_code == 404


def test_material_multimodal_empty_tables_graceful():
    client = TestClient(app)
    summary = client.get("/api/materials/assets_summary")
    assert summary.status_code == 200
    assert summary.json() == {"doc_chunks": 0, "doc_files": 0, "posters": 0}
    assert client.get("/api/materials/docs?q=读书会").json()["items"] == []
    assert client.get("/api/materials/posters?q=营养早餐").json()["items"] == []


def test_material_multimodal_docs_posters_and_image_search():
    import json
    from pathlib import Path
    from app.database import get_conn, get_db_path
    from app.material_multimodal import _visual_signature

    assets_dir = Path(get_db_path()).parent / "material_assets"
    (assets_dir / "picture").mkdir(parents=True, exist_ok=True)
    (assets_dir / "thumbs").mkdir(parents=True, exist_ok=True)
    (assets_dir / "docs").mkdir(parents=True, exist_ok=True)
    (assets_dir / "docs" / "doc_01.pdf").write_bytes(b"%PDF-1.4 fake pdf bytes")

    # Create two visually distinct posters (blue vertical long infographic vs green square poster)
    blue_bytes = _make_png(600, 1500, (30, 80, 170))
    green_bytes = _make_png(800, 800, (40, 160, 80))
    (assets_dir / "picture" / "p_blue.png").write_bytes(blue_bytes)
    (assets_dir / "thumbs" / "p_blue.jpg").write_bytes(blue_bytes)
    (assets_dir / "picture" / "p_green.png").write_bytes(green_bytes)
    (assets_dir / "thumbs" / "p_green.jpg").write_bytes(green_bytes)

    blue_sig = json.dumps(_visual_signature(Image.open(io.BytesIO(blue_bytes))).tolist())
    green_sig = json.dumps(_visual_signature(Image.open(io.BytesIO(green_bytes))).tolist())

    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS material_doc_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                article_id TEXT NOT NULL,
                article_title TEXT NOT NULL,
                asset_name TEXT NOT NULL,
                filename TEXT NOT NULL,
                ext TEXT NOT NULL,
                locator TEXT NOT NULL,
                text TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS material_posters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                article_id TEXT NOT NULL,
                article_title TEXT NOT NULL,
                asset_name TEXT NOT NULL,
                filename TEXT NOT NULL UNIQUE,
                thumb_filename TEXT NOT NULL,
                width INTEGER DEFAULT 0,
                height INTEGER DEFAULT 0,
                is_long_image INTEGER DEFAULT 0,
                visual_sig TEXT NOT NULL,
                caption TEXT DEFAULT ''
            );
            """
        )
        conn.execute(
            """INSERT INTO material_doc_chunks (article_id, article_title, asset_name, filename, ext, locator, text)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            ("ART01", "21天读书会官方工具包", "读书会实操指南.pdf", "doc_01.pdf", "pdf", "第 2 页", "读书会破冰话术：先聊日常睡眠与情绪压力，再邀请共读。"),
        )
        conn.execute(
            """INSERT INTO material_doc_chunks (article_id, article_title, asset_name, filename, ext, locator, text)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            ("ART01", "21天读书会官方工具包", "读书会实操指南.pdf", "doc_01.pdf", "pdf", "第 5 页", "读书会破冰话术复盘：通过21天小群打卡沉淀高活跃新朋友。"),
        )
        conn.execute(
            """INSERT INTO material_doc_chunks (article_id, article_title, asset_name, filename, ext, locator, text)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            ("ART02", "新人有礼活动制度", "新人有礼规则表.xlsx", "doc_02.xlsx", "xlsx", "表[文案] 第 3 行", "新客首单满额立减规则与企微跟进话术模板。"),
        )
        conn.execute(
            """INSERT INTO material_posters (article_id, article_title, asset_name, filename, thumb_filename, width, height, is_long_image, visual_sig, caption)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ("ART03", "美好生活营养早餐", "营养早餐21天打卡长图.png", "p_blue.png", "p_blue.jpg", 600, 1500, 1, blue_sig, "营养早餐打卡长图"),
        )
        conn.execute(
            """INSERT INTO material_posters (article_id, article_title, asset_name, filename, thumb_filename, width, height, is_long_image, visual_sig, caption)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            ("ART04", "植物营养春季沙龙", "春季沙龙邀请海报.png", "p_green.png", "p_green.jpg", 800, 800, 0, green_sig, "春季沙龙海报"),
        )
        conn.commit()

    client = TestClient(app)

    # 1. Summary counts (3 chunks across 2 distinct files)
    summary = client.get("/api/materials/assets_summary").json()
    assert summary == {"doc_chunks": 3, "doc_files": 2, "posters": 2}

    # 2. Whole-document aggregation: 2 matching chunks in doc_01.pdf collapse into 1 complete document!
    docs_res = client.get("/api/materials/docs", params={"q": "破冰话术", "ext": "pdf"}).json()
    assert docs_res["total"] == 1
    assert docs_res["items"][0]["filename"] == "doc_01.pdf"
    assert docs_res["items"][0]["hit_count"] == 2
    assert docs_res["items"][0]["matched_locators"] == ["第 2 页", "第 5 页"]
    assert docs_res["items"][0]["ext"] == "pdf"

    # 2b. Full document reader & original file download + path traversal guard
    detail_res = client.get("/api/materials/doc_detail/doc_01.pdf")
    assert detail_res.status_code == 200, detail_res.text
    detail_json = detail_res.json()
    assert detail_json["chunk_count"] == 2
    assert "第 2 页" in detail_json["markdown"] and "第 5 页" in detail_json["markdown"]
    assert detail_json["has_raw_file"] is True
    assert client.get(detail_json["download_url"]).status_code == 200
    assert client.get("/api/materials/doc_file/..%2Fsecret.pdf").status_code == 404
    assert client.get("/api/materials/doc_detail/..%2Fsecret.pdf").status_code == 404

    # 3. Posters text search + long_only filter
    long_res = client.get("/api/materials/posters", params={"long_only": "true"}).json()
    assert long_res["total"] == 1
    assert long_res["items"][0]["filename"] == "p_blue.png"

    text_res = client.get("/api/materials/posters", params={"q": "营养早餐"}).json()
    assert text_res["total"] == 1
    assert text_res["items"][0]["asset_name"] == "营养早餐21天打卡长图.png"

    # 4. Image-to-poster search ranks visually identical blue poster #1
    query_img = _make_png(600, 1500, (32, 82, 168))
    img_res = client.post(
        "/api/materials/search_by_image",
        files={"file": ("query.png", query_img, "image/png")},
        data={"hint": "营养早餐"},
    )
    assert img_res.status_code == 200, img_res.text
    img_json = img_res.json()
    assert img_json["items"][0]["filename"] == "p_blue.png"
    assert img_json["items"][0]["visual_similarity"] > 0.95

    # 5. Poster file serving + path traversal guard
    assert client.get("/api/materials/poster_file/thumb/p_blue.jpg").status_code == 200
    assert client.get("/api/materials/poster_file/full/p_blue.png").status_code == 200
    assert client.get("/api/materials/poster_file/full/..%2Fsecret.png").status_code == 404
    assert client.get("/api/materials/poster_file/evil/p_blue.png").status_code == 404
