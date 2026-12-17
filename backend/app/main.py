import json
import secrets
import base64
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request, Response
from app.config import get_settings
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.database import get_conn, init_db
from app.ingestion import add_case_from_text, preview_case
from app.material_index import get_materials_for_cases, search_materials, _summarize_attachments
from app.models import ChatRequest, ChatResponse, AddCaseRequest, AddCaseResponse
from app.pipeline import run_chat, run_chat_stream

@asynccontextmanager
async def lifespan(app):
    init_db()
    yield


app = FastAPI(title="AM Copilot", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"https?://(?:localhost|127\.0\.0\.1)(?::\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def demo_login(request: Request, call_next):
    cfg = get_settings()
    if cfg.demo_user or cfg.demo_password:
        if not (cfg.demo_user and cfg.demo_password):
            return Response("Incomplete demo login configuration", status_code=503)
        expected = b"Basic " + base64.b64encode(f"{cfg.demo_user}:{cfg.demo_password}".encode())
        if not secrets.compare_digest(request.headers.get("Authorization", "").encode(), expected):
            return Response(status_code=401, headers={"WWW-Authenticate": 'Basic realm="AM Copilot", charset="UTF-8"'})
    return await call_next(request)


@app.get("/api/stats")
def get_stats():
    with get_conn() as conn:
        cases = conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
        full_text_cases = conn.execute("SELECT COUNT(*) FROM cases WHERE has_full_text = 1").fetchone()[0]
        segments = conn.execute("SELECT COUNT(*) FROM segments").fetchone()[0]
        experiences = conn.execute("SELECT COUNT(*) FROM experiences").fetchone()[0]
        materials = conn.execute("SELECT COUNT(*) FROM materials").fetchone()[0]
        links = conn.execute("SELECT COUNT(*) FROM case_material_links").fetchone()[0]
        enriched_cities = conn.execute("SELECT COUNT(*) FROM cases WHERE city != '' AND city IS NOT NULL").fetchone()[0]
        enriched_ranks = conn.execute("SELECT COUNT(*) FROM cases WHERE rank_current != '' AND rank_current IS NOT NULL").fetchone()[0]
    return {
        "cases": cases,
        "full_text_cases": full_text_cases,
        "segments": segments,
        "experiences": experiences,
        "materials": materials,
        "case_material_links": links,
        "enriched_cities": enriched_cities,
        "enriched_ranks": enriched_ranks,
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
    case_dict["materials"] = get_materials_for_cases([cid])
    return case_dict


@app.get("/api/materials")
def list_materials(
    q: Optional[str] = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    if q and q.strip():
        items = search_materials(q.strip(), limit=limit, offset=offset)
        return {"total": len(items), "items": items}

    with get_conn() as conn:
        total = conn.execute("SELECT COUNT(*) FROM materials").fetchone()[0]
        rows = conn.execute(
            """SELECT id, article_id, title, substr(content, 1, 220) AS snippet, attachments
               FROM materials ORDER BY id ASC LIMIT ? OFFSET ?""",
            (limit, offset),
        ).fetchall()

    items = []
    for r in rows:
        atts, types = _summarize_attachments(r["attachments"])
        items.append({
            "id": r["id"],
            "article_id": r["article_id"],
            "material_title": r["title"],
            "snippet": (r["snippet"] or "").strip(),
            "attachment_count": len(atts),
            "attachment_types": types,
            "attachments": atts[:6],
        })
    return {"total": total, "items": items}


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    return await run_chat(req)


@app.post("/api/chat/stream")
async def chat_stream(req: ChatRequest):
    async def event_source():
        try:
            async for event, payload in run_chat_stream(req):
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
    return AddCaseResponse(case_id=parsed["case_id"], parsed=parsed)
