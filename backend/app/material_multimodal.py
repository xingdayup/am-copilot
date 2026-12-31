"""Standalone multimodal retrieval for the Material Library:
1. Search inside extracted DOCX / PDF / XLSX official material documents (`material_doc_chunks`).
2. Browse & text-search high-value posters/long infographics (`material_posters`).
3. Image-to-poster visual similarity search (perceptual visual signature + optional VLM semantic boost).
"""
from __future__ import annotations

import io
import json
import re
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
from PIL import Image

from urllib.parse import quote
from app.config import get_settings
from app.database import get_conn, get_db_path
from app.doc_preprocess import parse_frontmatter
from app.llm_client import vision_completion
from app.normalize import tokenize_bigrams

_SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff_.\-（）()【】《》\s]{1,140}$")
_MD_INDEX_CACHE_KEY: Optional[tuple] = None
_MD_INDEX_CACHE: Dict[str, Path] = {}


def _assets_root() -> Path:
    return Path(get_db_path()).parent / "material_assets"


def _md_materials_dir() -> Path:
    return Path(get_db_path()).parent / "markdown" / "materials"


def _find_material_md_path(filename: str) -> Optional[Path]:
    """Locate the standardized .md file in markdown/materials/ matching an original asset filename."""
    global _MD_INDEX_CACHE_KEY, _MD_INDEX_CACHE
    md_dir = _md_materials_dir()
    if not md_dir.is_dir():
        return None
    try:
        key = (str(md_dir.resolve()), md_dir.stat().st_mtime_ns)
    except OSError:
        return None
    if key != _MD_INDEX_CACHE_KEY:
        mapping: Dict[str, Path] = {}
        for p in md_dir.glob("*.md"):
            try:
                head = p.read_text(encoding="utf-8", errors="ignore")[:1200]
                meta, _ = parse_frontmatter(head)
                fn = str(meta.get("filename") or "")
                if fn:
                    mapping[fn] = p
                mapping[p.name] = p
            except OSError:
                continue
        _MD_INDEX_CACHE_KEY = key
        _MD_INDEX_CACHE = mapping
    return _MD_INDEX_CACHE.get(filename)


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return bool(row)


def _visual_signature(img: Image.Image) -> np.ndarray:
    rgb = img.convert("RGB")
    w, h = rgb.size
    small = rgb.resize((4, 4), Image.Resampling.BILINEAR)
    arr = np.asarray(small, dtype=np.float32).reshape(-1) / 255.0
    aspect = min(4.0, h / max(1.0, float(w))) / 4.0
    hsv = np.asarray(rgb.resize((16, 16), Image.Resampling.BILINEAR).convert("HSV"), dtype=np.float32) / 255.0
    sat = float(hsv[:, :, 1].mean())
    val = float(hsv[:, :, 2].mean())
    vec = np.concatenate([arr, np.array([aspect * 2.0, sat, val], dtype=np.float32)])
    norm = float(np.linalg.norm(vec))
    if norm > 1e-8:
        vec /= norm
    return vec


def get_material_asset_counts() -> Dict[str, int]:
    with get_conn() as conn:
        docs_chunks = 0
        docs_files = 0
        posters = 0
        if _table_exists(conn, "material_doc_chunks"):
            docs_chunks = int(conn.execute("SELECT COUNT(*) FROM material_doc_chunks").fetchone()[0])
            docs_files = int(conn.execute("SELECT COUNT(DISTINCT filename) FROM material_doc_chunks").fetchone()[0])
        if _table_exists(conn, "material_posters"):
            posters = int(conn.execute("SELECT COUNT(*) FROM material_posters").fetchone()[0])
    return {"doc_chunks": docs_chunks, "doc_files": docs_files, "posters": posters}


_PAGE_NO_LINE_RE = re.compile(r"^\s*(?:\d+\s*/\s*\d+|第\s*\d+\s*页|page\s*\d+)\s*$", re.I)
_SNIPPET_END_CHARS = set("。！？；!?;：:")


def _clean_material_snippet(raw: str, max_len: int = 160) -> str:
    """Normalize PDF/DOCX soft wraps, drop stray page numbers, and collapse vertical-title char lines."""
    lines = [ln.strip() for ln in (raw or "").splitlines() if ln.strip() and not _PAGE_NO_LINE_RE.match(ln)]
    if not lines:
        return ""
    merged: List[str] = []
    for ln in lines:
        if not merged:
            merged.append(ln)
            continue
        prev = merged[-1]
        if len(ln) <= 2 and len(prev) <= 12 and prev[-1] not in _SNIPPET_END_CHARS:
            merged[-1] = prev + ln
        elif (
            prev[-1] not in _SNIPPET_END_CHARS
            and re.search(r"[\u4e00-\u9fff]$", prev)
            and re.match(r"^[\u4e00-\u9fff《「“（(]", ln)
        ):
            merged[-1] = prev + ln
        else:
            merged.append(ln)
    text = re.sub(r"[-—_·.…]{3,}", " ", " ".join(merged))
    text = re.sub(r"\s{2,}", " ", text).strip()
    if len(text) > max_len:
        text = text[: max_len - 1].rstrip("，,、；; ") + "…"
    return text


def _clean_poster_snippet(poster: Dict[str, Any]) -> str:
    raw = (poster.get("caption") or "").strip()
    name = (poster.get("asset_name") or "").strip()
    if name and raw.startswith(name):
        raw = raw[len(name):].lstrip(" ·|-—:：")
    if raw:
        return re.sub(r"\s*\|\s*", " · ", raw)
    kind_cn = "竖版长图" if poster.get("is_long_image") else "宣传海报"
    return f"{kind_cn}（{poster.get('width', 0)}×{poster.get('height', 0)}）"


def search_material_docs(
    q: str = "",
    *,
    ext: str = "",
    limit: int = 30,
    offset: int = 0,
) -> Dict[str, Any]:
    """Document-level search across official DOCX / PDF / XLSX materials.

    Searches deep inside every chunk of `material_doc_chunks`, then aggregates hits back to
    WHOLE DOCUMENTS (1 result = 1 complete file, never duplicating cards for the same document).
    """
    with get_conn() as conn:
        if not _table_exists(conn, "material_doc_chunks"):
            return {"total": 0, "doc_files": 0, "items": []}

        doc_files = int(conn.execute("SELECT COUNT(DISTINCT filename) FROM material_doc_chunks").fetchone()[0])
        ext_clean = (ext or "").strip().lower()
        q_clean = (q or "").strip()
        where = "WHERE ext = ?" if ext_clean in ("pdf", "docx", "xlsx") else ""
        params: List[Any] = [ext_clean] if where else []

        if not q_clean:
            total = int(conn.execute(f"SELECT COUNT(DISTINCT filename) FROM material_doc_chunks {where}", params).fetchone()[0])
            rows = conn.execute(
                f"""SELECT MIN(id) AS id, article_id, article_title, asset_name, filename, ext,
                           locator, text, COUNT(*) AS total_chunks
                    FROM material_doc_chunks {where}
                    GROUP BY filename
                    ORDER BY MIN(id) ASC
                    LIMIT ? OFFSET ?""",
                params + [limit, offset],
            ).fetchall()
            return {
                "total": total,
                "doc_files": doc_files,
                "items": [
                    {
                        "id": r["id"],
                        "article_id": r["article_id"],
                        "article_title": r["article_title"],
                        "asset_name": r["asset_name"],
                        "filename": r["filename"],
                        "ext": r["ext"],
                        "locator": r["locator"],
                        "matched_locators": [],
                        "hit_count": 0,
                        "total_chunks": int(r["total_chunks"] or 1),
                        "snippet": _clean_material_snippet(r["text"]),
                        "download_url": f"/api/materials/doc_file/{quote(r['filename'], safe='')}",
                        "score": 1.0,
                    }
                    for r in rows
                ],
            }

        rows = conn.execute(
            f"SELECT id, article_id, article_title, asset_name, filename, ext, locator, text FROM material_doc_chunks {where}",
            params,
        ).fetchall()

    q_lower = q_clean.lower()
    q_parts = [p for p in re.findall(r"[\u4e00-\u9fff]{2,}|[a-z0-9]{2,}", q_lower) if len(p) >= 2]
    q_bigrams = set(tokenize_bigrams(q_lower))

    # Aggregate chunk scores into WHOLE DOCUMENTS (1 entry per filename)
    doc_chunk_totals: Dict[str, int] = {}
    doc_hits: Dict[str, Dict[str, Any]] = {}

    for r in rows:
        fn = r["filename"]
        doc_chunk_totals[fn] = doc_chunk_totals.get(fn, 0) + 1

        title_combo = f"{r['asset_name']} {r['article_title']}".lower()
        body_lower = (r["text"] or "").lower()
        score = 0.0
        if q_lower in title_combo:
            score += 14.0
        if q_lower in body_lower:
            score += 10.0
        for p in q_parts:
            if p in title_combo:
                score += 4.5
            if p in body_lower:
                score += 3.0
        if q_bigrams:
            ov = len(q_bigrams & set(tokenize_bigrams(title_combo + " " + body_lower[:400])))
            score += ov * 0.45

        if score < 2.0:
            continue

        entry = doc_hits.get(fn)
        if entry is None:
            doc_hits[fn] = {
                "best_score": score,
                "best_row": r,
                "hit_count": 1,
                "locators": [r["locator"]],
            }
        else:
            entry["hit_count"] += 1
            if r["locator"] not in entry["locators"] and len(entry["locators"]) < 4:
                entry["locators"].append(r["locator"])
            if score > entry["best_score"]:
                entry["best_score"] = score
                entry["best_row"] = r

    ranked_docs = []
    for fn, info in doc_hits.items():
        r = info["best_row"]
        # Document-level score: best chunk relevance + multi-hit depth bonus
        doc_score = info["best_score"] + 0.45 * min(info["hit_count"] - 1, 6)
        ranked_docs.append((
            doc_score,
            r["id"],
            {
                "id": r["id"],
                "article_id": r["article_id"],
                "article_title": r["article_title"],
                "asset_name": r["asset_name"],
                "filename": fn,
                "ext": r["ext"],
                "locator": r["locator"],
                "matched_locators": info["locators"],
                "hit_count": info["hit_count"],
                "total_chunks": doc_chunk_totals.get(fn, 1),
                "snippet": _clean_material_snippet(r["text"]),
                "download_url": f"/api/materials/doc_file/{quote(fn, safe='')}",
                "score": round(doc_score, 2),
            },
        ))

    ranked_docs.sort(key=lambda x: (-x[0], x[1]))
    picked = [item for _, _, item in ranked_docs]

    return {
        "total": len(picked),
        "doc_files": doc_files,
        "items": picked[offset : offset + limit],
    }


def get_material_doc_detail(filename: str) -> Optional[Dict[str, Any]]:
    """Return the full standardized Markdown document and metadata for a single official material file."""
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        return None

    with get_conn() as conn:
        if not _table_exists(conn, "material_doc_chunks"):
            return None
        rows = conn.execute(
            """SELECT id, article_id, article_title, asset_name, filename, ext, locator, text
               FROM material_doc_chunks WHERE filename = ? ORDER BY id ASC""",
            (filename,),
        ).fetchall()

    if not rows:
        return None

    first = rows[0]
    md_path = _find_material_md_path(filename)
    if md_path and md_path.is_file():
        raw_md = md_path.read_text(encoding="utf-8", errors="ignore")
        _, body = parse_frontmatter(raw_md)
        markdown = body.strip()
    else:
        # Clean fallback when only SQLite chunks are present (e.g. unit tests)
        blocks = [f"# {first['asset_name']}"]
        seen_loc = ""
        for r in rows:
            if r["locator"] != seen_loc:
                blocks.append(f"\n### {r['locator']}\n")
                seen_loc = r["locator"]
            blocks.append(r["text"])
        markdown = "\n\n".join(blocks).strip()

    raw_file = resolve_material_doc_path(filename)
    return {
        "article_id": first["article_id"],
        "article_title": first["article_title"],
        "asset_name": first["asset_name"],
        "filename": filename,
        "ext": first["ext"],
        "chunk_count": len(rows),
        "markdown": markdown,
        "has_raw_file": raw_file is not None,
        "download_url": f"/api/materials/doc_file/{quote(filename, safe='')}" if raw_file else None,
    }


def resolve_material_doc_path(filename: str) -> Optional[Path]:
    """Safely resolve an official material file path under material_assets/docs/."""
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        return None
    base = (_assets_root() / "docs").resolve()
    p = (base / filename).resolve()
    try:
        p.relative_to(base)
    except ValueError:
        return None
    return p if p.is_file() else None


def list_or_search_posters(
    q: str = "",
    *,
    long_only: bool = False,
    limit: int = 36,
    offset: int = 0,
) -> Dict[str, Any]:
    """Browse or text-search the 428 named high-value posters/long infographics."""
    with get_conn() as conn:
        if not _table_exists(conn, "material_posters"):
            return {"total": 0, "items": []}
        where = "WHERE is_long_image = 1" if long_only else ""
        rows = conn.execute(
            f"""SELECT id, article_id, article_title, asset_name, filename, thumb_filename,
                       width, height, is_long_image, caption
                FROM material_posters {where} ORDER BY id ASC"""
        ).fetchall()

    q_clean = (q or "").strip()
    items: List[Dict[str, Any]] = []
    if not q_clean:
        total = len(rows)
        page_rows = rows[offset : offset + limit]
        for r in page_rows:
            items.append(_poster_dict(r, 1.0))
        return {"total": total, "items": items}

    q_lower = q_clean.lower()
    q_parts = [p for p in re.findall(r"[\u4e00-\u9fff]{2,}|[a-z0-9]{2,}", q_lower) if len(p) >= 2]
    q_bigrams = set(tokenize_bigrams(q_lower))
    scored = []
    for r in rows:
        hay = f"{r['asset_name']} {r['article_title']} {r['caption']}".lower()
        sc = 0.0
        if q_lower in hay:
            sc += 12.0
        for p in q_parts:
            if p in r["asset_name"].lower():
                sc += 5.0
            elif p in hay:
                sc += 3.0
        if q_bigrams:
            sc += len(q_bigrams & set(tokenize_bigrams(hay))) * 0.5
        if sc >= 1.5:
            scored.append((sc, r))
    scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    return {
        "total": len(scored),
        "items": [_poster_dict(r, round(sc, 2)) for sc, r in scored[offset : offset + limit]],
    }


async def search_posters_by_image(
    raw_bytes: bytes,
    filename: str = "",
    *,
    hint: str = "",
    limit: int = 18,
) -> Dict[str, Any]:
    """Image-to-poster multimodal search: perceptual visual signature + optional VLM semantic keywords."""
    if not raw_bytes:
        raise ValueError("上传图片为空")
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.load()
            q_vec = _visual_signature(img)
            w, h = img.size
            fmt = (img.format or "PNG").upper()
            mime = "image/jpeg" if fmt in ("JPEG", "JPG") else "image/png"
    except Exception as exc:
        raise ValueError(f"无法解析上传图片：{exc}") from exc

    vlm_desc = ""
    if get_settings().vlm_gateway.enabled:
        try:
            vlm_desc = await vision_completion(
                raw_bytes,
                mime,
                "请用 40-100 字提取这张海报/图片的核心业务主题关键词（如读书会、营养早餐、大健康、招募召集令、产品卖点、活动流程等），方便以图搜图。",
                temperature=0.2,
                timeout_seconds=30.0,
            )
        except Exception:
            vlm_desc = ""

    sem_query = f"{hint} {Path(filename).stem if filename else ''} {vlm_desc}".strip().lower()
    sem_bigrams = set(tokenize_bigrams(sem_query))

    with get_conn() as conn:
        if not _table_exists(conn, "material_posters"):
            return {"total": 0, "vlm_description": vlm_desc, "query_size": [w, h], "items": []}
        rows = conn.execute(
            """SELECT id, article_id, article_title, asset_name, filename, thumb_filename,
                      width, height, is_long_image, visual_sig, caption
               FROM material_posters"""
        ).fetchall()

    scored = []
    for r in rows:
        try:
            v = np.asarray(json.loads(r["visual_sig"] or "[]"), dtype=np.float32)
            vis_sim = float(np.dot(q_vec, v)) if v.shape == q_vec.shape else 0.0
        except Exception:
            vis_sim = 0.0
        sem_sim = 0.0
        if sem_bigrams:
            hay_bg = set(tokenize_bigrams(f"{r['asset_name']} {r['article_title']} {r['caption']}".lower()))
            sem_sim = len(sem_bigrams & hay_bg) / max(1, len(sem_bigrams))
        # Blend visual similarity + semantic boost (stronger semantic weight when VLM or hint is present)
        score = vis_sim * 0.65 + sem_sim * (0.85 if (vlm_desc or hint) else 0.35)
        scored.append((score, vis_sim, r))

    scored.sort(key=lambda x: -x[0])
    return {
        "total": min(limit, len(scored)),
        "vlm_used": bool(vlm_desc),
        "vlm_description": vlm_desc,
        "query_size": [w, h],
        "items": [
            {**_poster_dict(r, round(sc, 3)), "visual_similarity": round(vs, 3)}
            for sc, vs, r in scored[:limit]
        ],
    }


def _poster_dict(r: sqlite3.Row, score: float) -> Dict[str, Any]:
    return {
        "id": r["id"],
        "article_id": r["article_id"],
        "article_title": r["article_title"],
        "asset_name": r["asset_name"],
        "filename": r["filename"],
        "width": int(r["width"] or 0),
        "height": int(r["height"] or 0),
        "is_long_image": bool(r["is_long_image"]),
        "caption": r["caption"] or "",
        "thumb_url": f"/api/materials/poster_file/thumb/{r['thumb_filename']}",
        "full_url": f"/api/materials/poster_file/full/{r['filename']}",
        "score": score,
    }


def resolve_material_poster_path(kind: str, filename: str) -> Optional[Path]:
    if kind not in ("thumb", "full"):
        return None
    if not filename or "/" in filename or "\\" in filename or ".." in filename:
        return None
    sub = "thumbs" if kind == "thumb" else "picture"
    base = (_assets_root() / sub).resolve()
    p = (base / filename).resolve()
    try:
        p.relative_to(base)
    except ValueError:
        return None
    return p if p.is_file() else None


_MAT_QUERY_FILLER_RE = re.compile(
    r"请(?:问|帮我)?|麻烦|帮我|有没有|找一下|找几个|找找|查一下|查找|给我|想要|想找|找|一些|几个|一个|"
    r"相关|配套|适用|活动|案例|的|和|与|及|或者|以及|还有|可以|哪里|下载|怎么|如何|"
    r"物料|资料|素材|课件|培训材料|文档|文件|海报|长图|图片|主背景|配图|视觉|宣传图|邀请图|视频|影片|pptx?|pdf|docx?|xlsx?",
    re.I,
)
_POSTER_INTENT_RE = re.compile(r"海报|长图|主背景|配图|视觉|宣传图|邀请图|召集令|图片", re.I)
_DOC_INTENT_RE = re.compile(r"文档|文件|指南|手册|方案|话术|表格|课件|ppt|pdf|docx|xlsx|开场|流程|介绍|卖点|成分|功效", re.I)


def _clean_material_query(query: str, terms: Optional[List[dict]] = None, extra: str = "") -> str:
    raw = (query or "").strip()
    cleaned = " ".join(re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9]{2,}", _MAT_QUERY_FILLER_RE.sub(" ", raw)))
    if not cleaned and extra:
        cleaned = " ".join(re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9]{2,}", _MAT_QUERY_FILLER_RE.sub(" ", extra)))
    if not cleaned:
        cleaned = raw
    expand = [
        str(t.get("meaning") or "").strip()
        for t in (terms or [])
        if isinstance(t, dict) and t.get("mode") == "expand" and t.get("meaning")
    ]
    if expand:
        cleaned = f"{cleaned} {' '.join(expand[:3])}".strip()
    return cleaned


def search_material_library(
    query: str,
    *,
    limit: int = 5,
    terms: Optional[List[dict]] = None,
    extra: str = "",
) -> List[Dict[str, Any]]:
    """Unified chat-facing retrieval against the standalone Official Material Library (docs + posters)."""
    q_search = _clean_material_query(query, terms=terms, extra=extra)
    if not q_search:
        return []

    wants_poster = bool(_POSTER_INTENT_RE.search(query or ""))
    wants_doc = bool(_DOC_INTENT_RE.search(query or ""))

    doc_res = search_material_docs(q_search, limit=limit)
    poster_res = list_or_search_posters(q_search, limit=limit)

    doc_items = [
        {
            "id": f"doc:{d['filename']}",
            "kind": "doc",
            "material_title": d["asset_name"] or d["filename"],
            "filename": d["filename"],
            "ext": d["ext"],
            "snippet": d["snippet"],
            "hit_count": d["hit_count"],
            "matched_locators": d["matched_locators"],
            "total_chunks": d["total_chunks"],
            "download_url": d["download_url"],
            "article_title": d.get("article_title") or "",
            "score": d["score"],
        }
        for d in doc_res.get("items") or []
    ]
    poster_items = [
        {
            "id": f"poster:{p['filename']}",
            "kind": "poster",
            "material_title": p["asset_name"] or p["filename"],
            "filename": p["filename"],
            "ext": Path(p["filename"]).suffix.lower().lstrip(".") or "jpg",
            "snippet": _clean_poster_snippet(p),
            "width": p["width"],
            "height": p["height"],
            "is_long_image": p["is_long_image"],
            "thumb_url": p["thumb_url"],
            "full_url": p["full_url"],
            "article_title": p.get("article_title") or "",
            "score": p["score"],
        }
        for p in poster_res.get("items") or []
    ]

    if wants_poster and not wants_doc:
        merged = poster_items[:limit]
        if len(merged) < limit:
            merged.extend(doc_items[: limit - len(merged)])
        return merged

    if wants_poster and wants_doc:
        merged: List[Dict[str, Any]] = []
        for i in range(limit):
            if i < len(doc_items) and len(merged) < limit:
                merged.append(doc_items[i])
            if i < len(poster_items) and len(merged) < limit:
                merged.append(poster_items[i])
        return merged[:limit]

    merged = doc_items[:limit]
    if len(merged) < limit:
        merged.extend(poster_items[: limit - len(merged)])
    return merged[:limit]
