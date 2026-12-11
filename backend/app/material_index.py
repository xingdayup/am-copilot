import pandas as pd
from collections import defaultdict
from typing import Dict, List

from app.database import get_conn


def build_material_index(path: str) -> Dict[str, dict]:
    df = pd.read_excel(path).fillna("")
    grouped = defaultdict(lambda: {"title": "", "content": "", "attachments": []})
    for _, r in df.iterrows():
        aid = r["文章ID"]
        grouped[aid]["title"] = r["文章标题"]
        grouped[aid]["content"] += " " + str(r["内容"])
        grouped[aid]["attachments"].append({"type": r.get("type"), "link": r.get("link"), "name": r.get("附件标题")})
    return grouped


def find_materials_for_case(case_title: str, index: Dict[str, dict], top: int = 5) -> List[dict]:
    hits = []
    for aid, info in index.items():
        if case_title in info["title"] or info["title"] in case_title:
            hits.append({"article_id": aid, **info})
    return hits[:top]


def persist_materials(path: str):
    index = build_material_index(path)
    with get_conn() as conn:
        for aid, info in index.items():
            conn.execute(
                "INSERT OR REPLACE INTO materials (article_id, title, content, attachments) VALUES (?,?,?,?)",
                (aid, info["title"], info["content"], str(info["attachments"])),
            )
        conn.commit()
