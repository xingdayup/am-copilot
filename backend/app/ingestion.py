import csv
import json
import os
import re
import pickle
from collections import Counter, defaultdict
from pathlib import Path

import pandas as pd
import numpy as np

from app.config import get_settings
from app.database import get_conn, get_index_meta, init_db, inspect_embedding_status, set_embedding_meta
from app.llm_client import chat_completion, get_embedding
from app.normalize import normalize_leader_field
from app.retrieval.bm25 import BM25Index
from app.retrieval.index import reset_hybrid_index_cache
from app.segmentation import classify_doc_type, split_case


EXPERIENCE_PROMPT = """你是一位资深的安利业务战略顾问（AM)。
请从下面的案例片段中，提取 1-3 条可以供其他 AM 借鉴的经验。
每条经验必须包含：
- problem: 这条经验解决的业务问题（简短，10-30 字）
- insight: 可借鉴的具体做法（50-200 字）
- perspective: "AM" 表示这是 AM 赋能的动作，"ABO" 表示这是领导人自己的做法
- evidence_quote: 原文中支持这条做法的简短引句（30-100 字）

请严格只使用原文中的事实，不要编造。如果片段中没有可借鉴的经验，返回空列表。
返回格式必须是 JSON: {"experiences": [...]}。"""


EXPERIENCE_SOURCE_TYPES = {"am_report", "abo_report", "video_qa"}


def load_cases(path: Path):
    df = pd.read_csv(path, encoding="utf-8-sig").fillna("")
    # Drop shell rows
    df = df[~((df["case_title"] == "") & (df["case_intro"] == "") & (df["content"] == "") & (df["leader_name"] == ""))]
    # Deduplicate by content hash
    df = df[~((df["content"] != "") & df["content"].duplicated())]
    return df


def build_segments(df) -> list:
    segments = []
    for _, row in df.iterrows():
        doc_type = classify_doc_type(row["case_title"], row["content"], row["article_title"])
        leaders = normalize_leader_field(row["leader_name"])
        case = {
            "id": row["key"],
            "title": row["case_title"],
            "intro": row["case_intro"],
            "content": row["content"],
            "leader": leaders[0] if leaders else "",
            "leaders": leaders,
            "doc_type": doc_type,
            "article_title": row["article_title"],
            "applicable": row["case_applicable_objects"],
            "has_full_text": bool(row["content"] and len(row["content"]) > 50),
        }
        segs = split_case(case)
        for s in segs:
            if len(s["text"].strip()) < 80:
                continue
            segments.append({
                "case_id": case["id"],
                "doc_type": doc_type,
                "segment_index": s["index"],
                "segment_title": s["title"],
                "text": s["text"].strip(),
                "case": case,
            })
    return segments


def filter_segments(segments: list) -> list:
    noise_keywords = ["视觉元素", "图片中", "品牌标识", "背景为", "左侧为", "右侧为", "上方为", "下方为"]
    filtered = []
    seen = set()
    allowed_types = EXPERIENCE_SOURCE_TYPES | {"intro_only"}
    for s in segments:
        text = s["text"]
        if s["doc_type"] not in allowed_types:
            continue
        if sum(1 for k in noise_keywords if k in text) >= 3 and len(text) < 300:
            continue
        key = (s["case_id"], text)
        if key in seen:
            continue
        seen.add(key)
        s["search_text"] = f"{s['case_id']} {s['segment_title']} {text}"
        filtered.append(s)
    return filtered


def save_cases_and_segments(df, segments: list):
    with get_conn() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO cases (id, title, intro, content, leader, leaders, city, city_tier, rank_current, rank_idx, doc_type, article_title, has_full_text) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(
                row["key"],
                row["case_title"],
                row["case_intro"],
                row["content"],
                normalize_leader_field(row["leader_name"])[0] if normalize_leader_field(row["leader_name"]) else "",
                json.dumps(normalize_leader_field(row["leader_name"]), ensure_ascii=False),
                "", "", "", 0,
                classify_doc_type(row["case_title"], row["content"], row["article_title"]),
                row["article_title"],
                int(bool(row["content"] and len(row["content"]) > 50))
            ) for _, row in df.iterrows()]
        )
        conn.executemany(
            "INSERT INTO segments (case_id, doc_type, segment_index, segment_title, text, search_text) VALUES (?,?,?,?,?,?)",
            [(s["case_id"], s["doc_type"], s["segment_index"], s["segment_title"], s["text"], s["search_text"]) for s in segments]
        )
        conn.commit()
        return [r["id"] for r in conn.execute("SELECT id FROM segments").fetchall()]


async def extract_experiences(segment_ids: list):
    import asyncio
    from app.llm_client import chat_completion

    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, case_id, text FROM segments WHERE doc_type != 'intro_only' AND case_id IN (SELECT id FROM cases WHERE has_full_text=1) AND id IN (%s)" % ",".join("?" * len(segment_ids)),
            segment_ids
        ).fetchall()

    semaphore = asyncio.Semaphore(8)

    async def _extract_one(row):
        messages = [
            {"role": "system", "content": EXPERIENCE_PROMPT},
            {"role": "user", "content": f"case_id: {row['case_id']}\n\n{row['text'][:3000]}"},
        ]
        async with semaphore:
            try:
                raw = await chat_completion(messages, json_mode=True)
                return row["id"], raw
            except Exception as e:
                return row["id"], f'{{"error": "{e}"}}'

    results = await asyncio.gather(*[_extract_one(r) for r in rows])
    return results


def save_experiences(results: list):
    experiences = []
    with get_conn() as conn:
        seg_to_case = {r["id"]: r["case_id"] for r in conn.execute("SELECT id, case_id FROM segments").fetchall()}
    for segment_id, raw in results:
        try:
            data = json.loads(raw)
            for e in data.get("experiences", []):
                experiences.append({
                    "segment_id": segment_id,
                    "case_id": seg_to_case.get(segment_id),
                    "problem": e.get("problem", ""),
                    "insight": e.get("insight", ""),
                    "perspective": e.get("perspective", "ABO"),
                    "evidence_quote": e.get("evidence_quote", ""),
                    "confidence": "medium",
                })
        except Exception:
            continue
    with get_conn() as conn:
        conn.executemany(
            "INSERT INTO experiences (segment_id, case_id, problem, insight, perspective, evidence_quote, confidence) VALUES (?,?,?,?,?,?,?)",
            [(e["segment_id"], e["case_id"], e["problem"], e["insight"], e["perspective"], e["evidence_quote"], e["confidence"]) for e in experiences]
        )
        conn.commit()


async def build_embeddings(segment_ids: list, model: str | None = None):
    if not segment_ids:
        return
    resolved_model = (model if model is not None else get_settings().embedding_gateway.model).strip()
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, text FROM segments WHERE id IN (%s)" % ",".join("?" * len(segment_ids)),
            segment_ids
        ).fetchall()
    texts = [r["text"] for r in rows]
    batch_size = 10
    all_embeddings = []
    for i in range(0, len(texts), batch_size):
        all_embeddings.extend(await get_embedding(texts[i:i+batch_size]))
    save_embeddings([r["id"] for r in rows], all_embeddings, model=resolved_model)


def save_embeddings(ids, vectors, model: str | None = None, replace_all: bool = False):
    """Persist segment embeddings while preventing mixed dimensions or models."""
    if not ids:
        return
    if len(ids) != len(vectors):
        raise ValueError("Embedding count does not match segment count")
    size = len(vectors[0]) if vectors and isinstance(vectors[0], (list, tuple)) else 0
    if not size or any(not isinstance(v, (list, tuple)) or len(v) != size for v in vectors):
        raise ValueError("Embedding dimensions do not match the archive")

    normalized_model = (model or "").strip() if model is not None else ""
    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if replace_all:
            conn.execute("UPDATE segments SET embedding=NULL")
        else:
            existing = conn.execute(
                "SELECT embedding FROM segments WHERE embedding IS NOT NULL AND embedding != '' LIMIT 1"
            ).fetchone()
            if existing:
                existing_size = len(json.loads(existing["embedding"]))
                if size != existing_size:
                    raise ValueError("Embedding dimensions do not match the archive")
                if normalized_model:
                    stored_model = get_index_meta(conn).get("embedding_model", "").strip()
                    if not stored_model:
                        raise ValueError("Archive embedding model is unrecorded; rebuild embeddings first")
                    if stored_model != normalized_model:
                        raise ValueError(
                            f"Embedding model does not match the archive ({stored_model} != {normalized_model})"
                        )
        conn.executemany(
            "UPDATE segments SET embedding=? WHERE id=?",
            [(json.dumps(list(vector)), sid) for sid, vector in zip(ids, vectors)],
        )
        if normalized_model:
            set_embedding_meta(conn, normalized_model, size)
        conn.commit()
    reset_hybrid_index_cache()


async def rebuild_embeddings(batch_size: int = 10, on_progress=None) -> dict:
    """Recompute all segment embeddings with the active embedding gateway in one atomic swap."""
    gateway = get_settings().embedding_gateway
    if not gateway.enabled:
        raise RuntimeError("Embedding gateway is not configured or offline")
    if batch_size < 1:
        raise ValueError("batch_size must be at least 1")

    with get_conn() as conn:
        rows = conn.execute("SELECT id, text FROM segments ORDER BY id").fetchall()
    valid_rows = [(r["id"], r["text"]) for r in rows if (r["text"] or "").strip()]
    if not valid_rows:
        return {
            "model": gateway.model,
            "dim": 0,
            "segments": 0,
            "total_segments": len(rows),
        }

    total_batches = (len(valid_rows) + batch_size - 1) // batch_size
    all_embeddings = []
    expected_dim = 0
    for batch_idx, start in enumerate(range(0, len(valid_rows), batch_size), start=1):
        batch = valid_rows[start:start + batch_size]
        vectors = await get_embedding([text for _, text in batch], timeout_seconds=30.0)
        if len(vectors) != len(batch):
            raise ValueError("Embedding response count does not match batch size")
        if not expected_dim:
            expected_dim = len(vectors[0])
        if not expected_dim or any(len(v) != expected_dim for v in vectors):
            raise ValueError("Embedding gateway returned inconsistent vector dimensions")
        all_embeddings.extend(vectors)
        if on_progress:
            on_progress(batch_idx, total_batches, len(all_embeddings), len(valid_rows))

    save_embeddings(
        [sid for sid, _ in valid_rows],
        all_embeddings,
        model=gateway.model,
        replace_all=True,
    )
    return {
        "model": gateway.model,
        "dim": expected_dim,
        "segments": len(valid_rows),
        "total_segments": len(rows),
    }


def build_bm25_index(segment_ids: list, out_path: Path):
    import pickle
    from app.retrieval.bm25 import BM25Index
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, search_text FROM segments WHERE id IN (%s)" % ",".join("?" * len(segment_ids)),
            segment_ids
        ).fetchall()
    index = BM25Index([r["search_text"] for r in rows])
    with open(out_path, "wb") as f:
        pickle.dump({"docs": [r["search_text"] for r in rows], "ids": [r["id"] for r in rows]}, f)
    return index


def preview_case(raw_text: str) -> dict:
    """Derive the exact profile used for admission without persisting or contacting a model."""
    from app.knowledge import metadata

    text = (raw_text or "").strip()
    if len(text) < 50:
        raise ValueError("原文太短，无法作为案例入库")

    with get_conn() as conn:
        duplicate = conn.execute("SELECT id FROM cases WHERE content=? LIMIT 1", (text,)).fetchone()
    if duplicate:
        raise ValueError(f"已存在相同正文，请先核对档案 {duplicate['id']}")

    # Simple rule-based field extraction
    title = ""
    first_line = text.splitlines()[0].strip() if text.splitlines() else ""
    if first_line and len(first_line) <= 60:
        title = first_line
    leader_match = re.search(r"(?:领导人姓名|姓名|分享嘉宾|领导人|主讲人|嘉宾|分享人)[：: \t]+([一-龥]{2,4})", text)
    leader = leader_match.group(1) if leader_match else ""
    city, tier, rank, idx = metadata({"title": title, "intro": text[:200], "leader": leader})
    return dict(title=title, leader=leader, city=city, city_tier=tier, rank_current=rank, rank_idx=idx)


async def add_case_from_text(raw_text: str) -> dict:
    import uuid
    text = raw_text.strip()
    profile = preview_case(text)
    title, leader = profile["title"], profile["leader"]
    leaders = normalize_leader_field(leader)
    case_id = "CASE" + uuid.uuid4().hex[:8].upper()

    with get_conn() as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT id FROM cases WHERE content=? LIMIT 1", (text,)).fetchone()
        if existing:
            raise ValueError(f"已存在相同正文，请先核对档案 {existing['id']}")
        conn.execute(
            "INSERT INTO cases (id, title, intro, content, leader, leaders, city, city_tier, rank_current, rank_idx, doc_type, article_title, has_full_text) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (case_id, title, text[:200], text, leader, json.dumps(leaders, ensure_ascii=False),
             "", "", "", 0, "am_report", title, 1),
        )
        cur = conn.execute(
            "INSERT INTO segments (case_id, doc_type, segment_index, segment_title, text, search_text) VALUES (?,?,?,?,?,?)",
            (case_id, "am_report", "1", title or "新增案例", text, f"{case_id} {title} {text}"),
        )
        segment_id = cur.lastrowid
        conn.commit()

    # Extract experiences (best effort, case is still usable if this fails)
    extracted = []
    try:
        images = [
            {"role": "system", "content": EXPERIENCE_PROMPT},
            {"role": "user", "content": f"case_id: {case_id}\n\n{text[:3000]}"},
        ]
        raw = await chat_completion(images, json_mode=True)
        data = json.loads(raw)
        extracted = data.get("experiences", []) or []
    except Exception:
        extracted = []

    extracted = [item for item in extracted if isinstance(item, dict)
                 and isinstance(item.get("evidence_quote"), str)
                 and item["evidence_quote"].strip() and item["evidence_quote"] in text
                 and isinstance(item.get("insight"), str)]
    if extracted:
        with get_conn() as conn:
            conn.executemany(
                "INSERT INTO experiences (segment_id, case_id, problem, insight, perspective, evidence_quote, confidence) VALUES (?,?,?,?,?,?,?)",
                [(segment_id, case_id, e.get("problem", ""), e.get("insight", ""),
                  e.get("perspective", "ABO"), e.get("evidence_quote", ""), "medium") for e in extracted],
            )
            conn.commit()

    from app.knowledge import compile_evidence
    with get_conn() as conn:
        compile_evidence(conn, case_id=case_id)
        card_count = conn.execute("SELECT COUNT(*) FROM experiences WHERE case_id=?", (case_id,)).fetchone()[0]
        conn.commit()

    # Embedding (best effort; skip network call when archive vectors use a different/unknown model)
    gateway = get_settings().embedding_gateway
    if gateway.enabled:
        with get_conn() as conn:
            vec_status = inspect_embedding_status(conn, gateway)["status"]
        if vec_status in ("matched", "empty"):
            try:
                emb = await get_embedding([text])
                save_embeddings([segment_id], emb, model=gateway.model)
            except Exception:
                pass

    return {
        "case_id": case_id,
        "title": title,
        "leader": leader,
        "segment_id": segment_id,
        "experiences": card_count,
    }


async def build_index():
    settings = get_settings()
    init_db()
    # Never silently discard incrementally added archives.
    with get_conn() as conn:
        if conn.execute("SELECT 1 FROM cases LIMIT 1").fetchone():
            raise RuntimeError("Database already contains archives. Use prepare_data.py or build into a new database.")
    # Clear previous build to keep the index idempotent
    with get_conn() as conn:
        conn.execute("DELETE FROM experiences")
        conn.execute("DELETE FROM segments")
        conn.execute("DELETE FROM cases")
        conn.commit()
    df = load_cases(settings.data_dir / "case.csv")
    segments = build_segments(df)
    segments = filter_segments(segments)
    segment_ids = save_cases_and_segments(df, segments)
    if settings.online:
        results = await extract_experiences(segment_ids)
        save_experiences(results)
    from app.knowledge import compile_evidence
    with get_conn() as conn:
        compile_evidence(conn)
        conn.commit()
        segment_ids = [r[0] for r in conn.execute("SELECT id FROM segments ORDER BY id")]
    if settings.embedding_gateway.enabled:
        try:
            await build_embeddings(segment_ids)
        except Exception as exc:
            print("Using lexical index:", type(exc).__name__)
    # Build BM25
    build_bm25_index(segment_ids, settings.data_dir / "bm25.pkl")
    # Build materials from other.xlsx if present
    other_xlsx = settings.data_dir / "other.xlsx"
    if other_xlsx.exists():
        from app.material_index import persist_materials, link_cases_to_materials
        n = persist_materials(str(other_xlsx))
        links = link_cases_to_materials()
        print(f"materials: {n} articles, {links} case-material links")
    # Build dense index files
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, embedding FROM segments WHERE embedding IS NOT NULL AND id IN (%s) ORDER BY id" % ",".join("?" * len(segment_ids)),
            segment_ids
        ).fetchall()
    ids = [r["id"] for r in rows]
    embeddings = np.array([json.loads(r["embedding"]) for r in rows])
    with open(settings.data_dir / "dense_ids.json", "w", encoding="utf-8") as f:
        json.dump(ids, f, ensure_ascii=False)
    np.save(settings.data_dir / "dense.npy", embeddings)
    print(f"Built index with {len(segment_ids)} segments and experiences.")
