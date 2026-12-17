import json
import math
import re
from collections import defaultdict
from typing import Dict, List

from openpyxl import load_workbook

from app.database import get_conn


_MAT_CACHE_KEY = None
_MAT_CACHE = None


def _norm_title(s: str) -> str:
    return re.sub(r"[\s《》「」“”\"'：:｜|]", "", str(s))


def _summarize_attachments(raw_json: str) -> tuple[list[dict], list[str]]:
    if not raw_json:
        return [], []
    try:
        atts = json.loads(raw_json)
    except Exception:
        return [], []
    cleaned = []
    types = []
    for a in atts:
        if not isinstance(a, dict):
            continue
        t = (a.get("type") or "").strip().lower()
        name = (a.get("name") or "").strip()
        link = (a.get("link") or "").strip()
        if t == "text" and not name and not link:
            continue
        if t and t not in types:
            types.append(t)
        cleaned.append({"type": t or "file", "name": name, "link": link})
    return cleaned, types


def build_material_index(path: str) -> Dict[str, dict]:
    # Keep the original rows separate even when a CMS article groups several attachments.
    grouped = defaultdict(lambda: {"title": "", "content": "", "attachments": [], "sections": []})
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = iter(book.active.values)
        fields = next(rows)
        for sheet_row, cells in enumerate(rows, 2):
            r = dict(zip(fields, cells))
            if not r["文章ID"]:
                continue
            item = grouped[str(r["文章ID"])]
            item["title"] = str(r["文章标题"] or "")
            start = len(item["content"]) + 1
            body = str(r["内容"]) if r["内容"] is not None else ""
            item["content"] += " " + body
            if body:
                item["sections"].append((sheet_row, start, start + len(body)))
            item["attachments"].append({
                "type": str(r.get("type") or ""),
                "link": str(r.get("link") or ""),
                "name": str(r.get("附件标题") or ""),
            })
    finally:
        book.close()
    return grouped


def index_sections(conn, index):
    """Backfill only if every source is identical; never renumber existing materials."""
    articles = conn.execute("SELECT id, article_id, title, content FROM materials").fetchall()
    if len(articles) != len(index) or {str(r[1]) for r in articles} != set(index):
        raise ValueError("CMS identifiers differ from the workbook")
    entries = []
    for mid, aid, title, text in articles:
        item = index[str(aid)]
        if text != item["content"] or title != item["title"]:
            raise ValueError(f"CMS record {mid} differs from source")
        entries.extend((mid, *section) for section in item["sections"])
    conn.execute("""CREATE TABLE IF NOT EXISTS material_sections(
        material_id INTEGER NOT NULL, sheet_row INTEGER NOT NULL,
        start_pos INTEGER NOT NULL, end_pos INTEGER NOT NULL,
        PRIMARY KEY(material_id, sheet_row))""")
    conn.execute("DELETE FROM material_sections")
    conn.executemany("INSERT INTO material_sections VALUES(?,?,?,?)", entries)
    return len(entries)


def persist_materials(path: str):
    index = build_material_index(path)
    with get_conn() as conn:
        conn.execute("DELETE FROM materials")
        for aid, info in index.items():
            conn.execute(
                "INSERT INTO materials (article_id, title, content, attachments) VALUES (?,?,?,?)",
                (aid, info["title"], info["content"], json.dumps(info["attachments"], ensure_ascii=False)),
            )
        index_sections(conn, index)
        conn.commit()
    return len(index)


def _source_passages(body, sections):
    from app.knowledge import passages

    for row, start, end in sections:
        for off, text in passages(body[start:end], "content"):
            yield start + off, text, row


def link_cases_to_materials():
    """Match cases.article_title to materials.title and store links."""
    with get_conn() as conn:
        cases = conn.execute("SELECT id, article_title FROM cases WHERE article_title != ''").fetchall()
        materials = conn.execute("SELECT id, article_id, title FROM materials").fetchall()
        conn.execute("DELETE FROM case_material_links")

        title_map = {_norm_title(m["title"]): m["id"] for m in materials}
        links = []
        for c in cases:
            nt = _norm_title(c["article_title"])
            if nt in title_map:
                links.append((c["id"], title_map[nt], "title_exact"))
        conn.executemany(
            "INSERT INTO case_material_links (case_id, material_id, link_reason) VALUES (?,?,?)",
            links,
        )
        conn.commit()
    return len(links)


def get_materials_for_cases(case_ids: List[str]) -> List[dict]:
    if not case_ids:
        return []
    with get_conn() as conn:
        rows = conn.execute(
            f"""SELECT cml.case_id, m.id, m.article_id, m.title, m.attachments
                FROM case_material_links cml
                JOIN materials m ON cml.material_id = m.id
                WHERE cml.case_id IN ({','.join('?' * len(case_ids))})""",
            case_ids,
        ).fetchall()
    out = []
    seen = set()
    for r in rows:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        atts, types = _summarize_attachments(r["attachments"])
        out.append({
            "id": r["id"],
            "article_id": r["article_id"],
            "case_id": r["case_id"],
            "material_title": r["title"],
            "attachment_count": len(atts),
            "attachment_types": types,
            "attachments": atts[:8],
        })
    return out


def _materials():
    from app.database import get_db_path
    from pathlib import Path
    global _MAT_CACHE, _MAT_CACHE_KEY
    with get_conn() as conn:
        key = (get_db_path(), Path(get_db_path()).stat().st_mtime_ns)
        if key == _MAT_CACHE_KEY and _MAT_CACHE is not None:
            return _MAT_CACHE
        items = []
        for row in conn.execute("SELECT * FROM materials ORDER BY id"):
            atts, types = _summarize_attachments(row["attachments"])
            items.append((row["id"], row["article_id"], row["title"] or "", row["content"] or "",
                          atts, types, " ".join(a["name"] for a in atts)))
    _MAT_CACHE_KEY, _MAT_CACHE = key, items
    return items


def attachment_match(item, fmt):
    if fmt == "image":
        return item["type"] == "image" or re.search(r"\.(png|jpe?g|psd|ai|zip)\b", item["name"] + " " + item["link"], re.I)
    if fmt == "video":
        return item["type"] == "video" or re.search(r"\.(mp4|mov|m4v)\b", item["name"] + " " + item["link"], re.I)
    return re.search(r"\.pptx?\b|演示文稿", item["name"] + " " + item["link"], re.I)


def search_materials(query: str, limit: int = 6, terms=None, extra="", offset=0) -> List[dict]:
    from app.retrieval.archive import focus, overlap, phrase_score, query_terms
    from collections import Counter
    if not query.strip():
        return []
    choices = _materials()
    fmt = "ppt" if re.search("ppt", query, re.I) else "image" if re.search("海报|主背景|图片", query) else "video" if re.search("影片|视频(?!号)", query) else ""
    tokens = query_terms(query, terms, extra)
    if not tokens and not fmt:
        return []
    terms_pair = re.search(r"([一-龥A-Za-z]{2,10})(?:和|与|加|搭配)([一-龥A-Za-z]{2,8}?)(?:搭配|一起|配合|组合|混合|共同|使用)", query)
    pair = []
    if terms_pair:
        pair = [p.replace("蛋白质粉","蛋白粉") for p in terms_pair.groups()]
    parts = focus(query).split()
    freq = Counter()
    candidates = []
    for item in choices:
        idx, aid, title, body, atts, types, labels = item
        haystack = (title + labels + body).lower()
        matches = [t for t in tokens if t in haystack]
        if not matches and not (not tokens and any(attachment_match(a, fmt) for a in atts)):
            continue
        candidates.append((item, matches))
        freq.update(matches)
    weights = {k: v * math.log(1 + len(choices) / (1 + freq[k])) for k, v in tokens.items()}
    ranked = []
    entity = re.search(r"[\u4e00-\u9fff]{2,12}(?:饮品|饮料|饮|片|粉|精华|胶囊|净水器|面霜|乳液|面膜|系列)", query)
    required = entity[0] if entity else ""
    required = re.sub(r"^(帮我找一下|帮我找|请介绍|请问|有关|安利|纽崔莱)+", "", required).removesuffix("系列")
    short = re.sub(r"(?:饮品|饮料|胶囊|精华|净水器|面霜|乳液|面膜)$", "", required)
    brand_key = short[-2:] if len(short) >= 4 and short != required else ""
    for item, matches in candidates:
        idx, aid, title, body, atts, types, labels = item
        score = sum(weights[k] for k in matches)
        if tokens and not any(tokens[k] >= .8 and (weights[k] > 1.4 or len(k)>2 or len(choices)<15) for k in matches):
            continue
        if required:
            if brand_key and brand_key not in title + body + labels and required not in title + body + labels:
                continue
            if required in title + body + labels:
                score += 28
            elif brand_key and brand_key in title + body + labels:
                score += 21
            elif len(required) >= 4 and required[-4:] not in title + body + labels:
                score *= .15
        score += 1.1 * overlap(title, weights) + overlap(labels, weights)
        score += 2 * phrase_score(title + " " + labels, parts) + phrase_score(body, parts)
        if pair and all(p in (title + body + labels).replace("蛋白质粉","蛋白粉") for p in pair):
            score += 60
            if any(all(p in line.replace("蛋白质粉", "蛋白粉") for p in pair) for line in body.splitlines()):
                score += 40
        if fmt and any(attachment_match(a, fmt) for a in atts):
            score *= 1.55
        ranked.append((score, item))
    ranked.sort(key=lambda r: -r[0])
    selected = ranked[offset:offset+limit]
    if not selected:
        return []
    ids = [row[0] for _, row in selected]
    with get_conn() as conn:
        details = {r["id"]: (r["content"] or "", r["attachments"]) for r in conn.execute(
            f"SELECT id,content,attachments FROM materials WHERE id IN ({','.join('?' * len(ids))})", ids)}
        sections = defaultdict(list)
        indexed = bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='material_sections'").fetchone())
        if indexed:
            for mid, sheet_row, start, end in conn.execute(
                    f"SELECT * FROM material_sections WHERE material_id IN ({','.join('?' * len(ids))}) ORDER BY sheet_row", ids):
                sections[mid].append((sheet_row, start, end))
    output = []
    for score, item in selected:
        idx, aid, title, _, atts, types, labels = item
        body, raw_files = details[idx]
        ordered = sorted(atts, key=lambda a: (bool(fmt and attachment_match(a, fmt)), overlap(a["name"], weights)), reverse=True)
        ranges = sections[idx]
        if not indexed:
            # Old merged articles cannot be quoted safely until reindexed.
            try:
                if len(json.loads(raw_files or "[]")) <= 1:
                    ranges = [(None, 0, len(body))]
            except (TypeError, ValueError):
                pass
        quotes = sorted((p for p in _source_passages(body, ranges) if not brand_key or brand_key in p[1]), key=lambda p:
            (60 if pair and all(t in p[1].replace("蛋白质粉","蛋白粉") for t in pair) else 0) +
            (20 if required and required in p[1] else 0) + overlap(p[1], weights) + phrase_score(p[1], parts) + min(60, len(p[1]))*.015, reverse=True)
        quotes = [{"offset": pos, "text": s, "sheet_row": origin} for pos, s, origin in quotes
                  if overlap(s, weights) > 0 or (brand_key and brand_key in s)][:3]
        output.append({"id": idx, "article_id": aid, "material_title": title, "score": round(score, 2),
                       "snippet": quotes[0]["text"] if quotes else "", "quotes": quotes,
                       "attachment_count": len(atts), "attachment_types": types,
                       "attachments": ordered[:6], "requested_format": fmt,
                       "format_match": not fmt or any(bool(attachment_match(a, fmt)) for a in atts)})
    return output
