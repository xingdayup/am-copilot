import json
from typing import List, Dict

from app.database import get_conn


def lookup_person(name: str) -> List[Dict]:
    """Find cases led by a person. Falls back to content-mention search for nicknames."""
    if not name or not isinstance(name, str):
        return []
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT * FROM cases WHERE leader LIKE ? OR leaders LIKE ?",
            (f"%{name}%", f"%{name}%"),
        )
        rows = [dict(r) for r in cur.fetchall()]
        if not rows:
            # Nickname fallback: the name appears in the body text
            cur = conn.execute(
                "SELECT * FROM cases WHERE content LIKE ? LIMIT 10",
                (f"%{name}%",),
            )
            rows = [dict(r) for r in cur.fetchall()]
    return rows


def search_cases_by_keywords(keywords: List[str], limit: int = 5) -> List[Dict]:
    """Case-level (not experience-level) fallback for topics without extracted experiences."""
    rows = []
    with get_conn() as conn:
        for kw in keywords:
            if not kw:
                continue
            cur = conn.execute(
                "SELECT id, title, intro, leader, doc_type FROM cases WHERE title LIKE ? OR intro LIKE ? LIMIT ?",
                (f"%{kw}%", f"%{kw}%", limit),
            )
            rows.extend(dict(r) for r in cur.fetchall())
    # Deduplicate by id
    seen = set()
    out = []
    for r in rows:
        if r["id"] in seen:
            continue
        seen.add(r["id"])
        out.append(r)
    return out[:limit]
