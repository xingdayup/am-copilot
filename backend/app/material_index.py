import json
import re
from collections import defaultdict
from typing import Dict, List

import pandas as pd

from app.database import get_conn


def _norm_title(s: str) -> str:
    return re.sub(r"[\s《》「」“”\"'：:｜|]", "", str(s))


def build_material_index(path: str) -> Dict[str, dict]:
    df = pd.read_excel(path).fillna("")
    grouped = defaultdict(lambda: {"title": "", "content": "", "attachments": []})
    for _, r in df.iterrows():
        aid = r["文章ID"]
        grouped[aid]["title"] = r["文章标题"]
        grouped[aid]["content"] += " " + str(r["内容"])
        grouped[aid]["attachments"].append({
            "type": r.get("type"),
            "link": r.get("link"),
            "name": r.get("附件标题"),
        })
    return grouped


def persist_materials(path: str):
    index = build_material_index(path)
    with get_conn() as conn:
        conn.execute("DELETE FROM materials")
        for aid, info in index.items():
            conn.execute(
                "INSERT INTO materials (article_id, title, content, attachments) VALUES (?,?,?,?)",
                (aid, info["title"], info["content"], json.dumps(info["attachments"], ensure_ascii=False)),
            )
        conn.commit()
    return len(index)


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
            f"""SELECT cml.case_id, m.id, m.title, m.attachments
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
        atts = json.loads(r["attachments"]) if r["attachments"] else []
        out.append({
            "case_id": r["case_id"],
            "material_title": r["title"],
            "attachment_count": len(atts),
        })
    return out
