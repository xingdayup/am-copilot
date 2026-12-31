import json
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse

from app import auth
from app.config import get_settings
from app.database import get_conn, init_db, inspect_embedding_status
from app.ingestion import add_case_from_text, preview_case
from app.material_multimodal import (
    get_material_asset_counts,
    get_material_doc_detail,
    list_or_search_posters,
    resolve_material_doc_path,
    resolve_material_poster_path,
    search_material_docs,
    search_posters_by_image,
)
from app.models import ChatRequest, ChatResponse, AddCaseRequest, AddCaseResponse, WikiCompileRequest
from app.multimodal import (
    attach_staged_media,
    list_case_media,
    parse_multimodal_upload,
    resolve_case_media_path,
    resolve_staging_media_path,
)
from app.pipeline import run_chat, run_chat_stream
from app.wiki_compiler import compile_wiki, lint_wiki, refresh_wiki_for_case
from app.wiki_store import get_wiki_page, list_wiki_pages


@asynccontextmanager
async def lifespan(app):
    init_db()
    app.state.sessions = {}
    app.state.failed_logins = []
    yield
    app.state.sessions.clear()


app = FastAPI(title="AM Copilot", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(?:localhost|127\.0\.0\.1)(?::\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
)


app.middleware("http")(auth.protect)
app.include_router(auth.router)


@app.get("/api/stats")
def get_stats():
    with get_conn() as conn:
        cases = conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
        full_text_cases = conn.execute("SELECT COUNT(*) FROM cases WHERE has_full_text = 1").fetchone()[0]
        segments = conn.execute("SELECT COUNT(*) FROM segments").fetchone()[0]
        experiences = conn.execute("SELECT COUNT(*) FROM experiences").fetchone()[0]
        enriched_cities = conn.execute("SELECT COUNT(*) FROM cases WHERE city != '' AND city IS NOT NULL").fetchone()[0]
        enriched_ranks = conn.execute("SELECT COUNT(*) FROM cases WHERE rank_current != '' AND rank_current IS NOT NULL").fetchone()[0]
        embedding = inspect_embedding_status(conn, get_settings().embedding_gateway)
    asset_counts = get_material_asset_counts()
    wiki_summary = list_wiki_pages()
    return {
        "cases": cases,
        "full_text_cases": full_text_cases,
        "segments": segments,
        "experiences": experiences,
        "materials": asset_counts["doc_files"] + asset_counts["posters"],
        "material_docs": asset_counts["doc_files"],
        "material_posters": asset_counts["posters"],
        "enriched_cities": enriched_cities,
        "enriched_ranks": enriched_ranks,
        "wiki_pages": wiki_summary["all_total"],
        "wiki_verified": wiki_summary["verified_count"],
        "embedding": embedding,
    }


@app.get("/api/topics")
def topics():
    with get_conn() as conn:
        rows = conn.execute("""SELECT topic, COUNT(DISTINCT case_id) AS count
                               FROM evidence_topics GROUP BY topic ORDER BY count DESC""").fetchall()
    return [dict(r) for r in rows]


@app.get("/api/cases")
def list_cases(
    q: Optional[str] = Query(default=None),
    city_tier: Optional[str] = Query(default=None),
    doc_type: Optional[str] = Query(default=None),
    topic: Optional[str] = Query(default=None),
    only_with_experiences: bool = Query(default=False),
    limit: int = Query(default=40, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
):
    where = ["1=1"]
    params = []
    if q and q.strip():
        like = f"%{q.strip()}%"
        where.append("(c.id LIKE ? OR c.title LIKE ? OR c.leaders LIKE ? OR c.city LIKE ? OR c.intro LIKE ?)")
        params.extend([like, like, like, like, like])
    if city_tier and city_tier.strip():
        where.append("c.city_tier LIKE ?")
        params.append(f"%{city_tier.strip()}%")
    if doc_type == "intro_only":
        where.append("c.has_full_text=0")
    elif doc_type and doc_type.strip():
        where.append("c.doc_type = ?")
        params.append(doc_type.strip())
    if topic:
        where.append("EXISTS(SELECT 1 FROM evidence_topics t WHERE t.case_id=c.id AND t.topic=?)")
        params.append(topic)
    if only_with_experiences:
        where.append("EXISTS (SELECT 1 FROM experiences e WHERE e.case_id = c.id)")

    where_sql = " AND ".join(where)
    with get_conn() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM cases c WHERE {where_sql}", params).fetchone()[0]
        rows = conn.execute(
            f"""SELECT c.id, c.title, c.leader, c.city, c.city_tier, c.rank_current,
                       c.doc_type, c.has_full_text, substr(c.intro, 1, 180) AS intro_preview,
                       (SELECT COUNT(*) FROM experiences e WHERE e.case_id = c.id) AS exp_count,
                       (SELECT COUNT(*) FROM case_material_links l WHERE l.case_id = c.id) AS material_count
                FROM cases c
                WHERE {where_sql}
                ORDER BY exp_count DESC, c.id ASC
                LIMIT ? OFFSET ?""",
            params + [limit, offset],
        ).fetchall()

    return {
        "total": total,
        "items": [dict(r) for r in rows],
    }


@app.get("/api/cases/{case_id}")
def get_case_detail(case_id: str):
    cid = case_id.strip().upper()
    with get_conn() as conn:
        row = conn.execute(
            """SELECT id, title, intro, content, leader, leaders, city, city_tier,
                      rank_current, rank_idx, doc_type, article_title, has_full_text
               FROM cases WHERE id = ?""",
            (cid,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"未找到案例 {cid}")

        exps = conn.execute(
            """SELECT id, problem, insight, perspective, evidence_quote, confidence
               FROM experiences WHERE case_id = ? ORDER BY id ASC""",
            (cid,),
        ).fetchall()

    case_dict = dict(row)
    try:
        case_dict["leaders"] = json.loads(case_dict["leaders"]) if case_dict.get("leaders") else []
    except Exception:
        case_dict["leaders"] = []
    case_dict["has_full_text"] = bool(case_dict.get("has_full_text"))
    case_dict["experiences"] = [dict(e) for e in exps]
    case_dict["media"] = list_case_media(cid)
    return case_dict


@app.get("/api/cases/{case_id}/media/{filename}")
def get_case_media_file(case_id: str, filename: str):
    path = resolve_case_media_path(case_id, filename)
    if not path:
        raise HTTPException(status_code=404, detail="未找到该案例配图")
    return FileResponse(path)


@app.get("/api/media/staging/{token}/{filename}")
def get_staging_media_file(token: str, filename: str):
    path = resolve_staging_media_path(token, filename)
    if not path:
        raise HTTPException(status_code=404, detail="临时预览图片不存在或已过期")
    return FileResponse(path)


@app.post("/api/parse_case_file")
async def parse_case_file(file: UploadFile = File(...)):
    raw = await file.read()
    try:
        return await parse_multimodal_upload(file.filename or "upload", raw)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/materials/assets_summary")
def api_material_assets_summary():
    return get_material_asset_counts()


@app.get("/api/materials/docs")
def api_search_material_docs(
    q: Optional[str] = Query(default=None),
    ext: Optional[str] = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return search_material_docs(q or "", ext=ext or "", limit=limit, offset=offset)


@app.get("/api/materials/posters")
def api_search_material_posters(
    q: Optional[str] = Query(default=None),
    long_only: bool = Query(default=False),
    limit: int = Query(default=36, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    return list_or_search_posters(q or "", long_only=long_only, limit=limit, offset=offset)


@app.post("/api/materials/search_by_image")
async def api_search_posters_by_image(
    file: UploadFile = File(...),
    hint: str = Form(default=""),
):
    raw = await file.read()
    if len(raw) > 15 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="上传图片不能超过 15 MB")
    try:
        return await search_posters_by_image(raw, filename=file.filename or "", hint=hint)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/materials/poster_file/{kind}/{filename}")
def api_get_material_poster_file(kind: str, filename: str):
    path = resolve_material_poster_path(kind, filename)
    if not path:
        raise HTTPException(status_code=404, detail="未找到该物料海报图片")
    return FileResponse(path)


@app.get("/api/materials/doc_detail/{filename}")
def api_get_material_doc_detail(filename: str):
    detail = get_material_doc_detail(filename)
    if not detail:
        raise HTTPException(status_code=404, detail="未找到该官方文档内容")
    return detail


@app.get("/api/materials/doc_file/{filename}")
def api_get_material_doc_file(filename: str):
    path = resolve_material_doc_path(filename)
    if not path:
        raise HTTPException(status_code=404, detail="未找到该官方文档原件")
    return FileResponse(path, filename=path.name)


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    return await run_chat(req)


@app.post("/api/chat/stream")
async def chat_stream(req: ChatRequest, request: Request):
    async def event_source():
        try:
            async for event, payload in run_chat_stream(req):
                if get_settings().demo_user and not auth.remaining(request):
                    return
                data = json.dumps(payload, ensure_ascii=False)
                yield f"event: {event}\ndata: {data}\n\n"
        except Exception as e:
            data = json.dumps({"message": str(e)}, ensure_ascii=False)
            yield f"event: error\ndata: {data}\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.post("/api/preview_case")
def preview(req: AddCaseRequest):
    try:
        return preview_case(req.raw_text)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/add_case", response_model=AddCaseResponse)
async def add_case(req: AddCaseRequest):
    try:
        parsed = await add_case_from_text(req.raw_text)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if req.media_token:
        attached = attach_staged_media(parsed["case_id"], req.media_token)
        if attached:
            parsed["media_count"] = len(attached)
            parsed["media"] = attached
    try:
        updated_wiki = await refresh_wiki_for_case(parsed["case_id"], use_llm=False)
        if updated_wiki:
            parsed["wiki_updated"] = updated_wiki
    except Exception:
        pass
    return AddCaseResponse(case_id=parsed["case_id"], parsed=parsed)


@app.get("/api/wiki")
def api_list_wiki(
    kind: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
):
    return list_wiki_pages(kind=kind, q=q)


@app.get("/api/wiki/{page_id}")
def api_get_wiki_page(page_id: str):
    page = get_wiki_page(page_id)
    if not page:
        raise HTTPException(status_code=404, detail=f"未找到方法论百科页面 {page_id}")
    return page


@app.post("/api/wiki/lint")
def api_lint_wiki():
    return lint_wiki(write_back=True)


@app.post("/api/wiki/compile")
async def api_compile_wiki(req: WikiCompileRequest):
    return await compile_wiki(
        use_llm=req.use_llm,
        force=req.force,
        only_id=req.page_id or None,
    )
