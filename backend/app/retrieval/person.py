import json
from typing import List, Dict

from app.database import get_conn


def lookup_person(name: str) -> List[Dict]:
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT * FROM cases WHERE leader LIKE ? OR leaders LIKE ?",
            (f"%{name}%", f"%{name}%"),
        )
        rows = cur.fetchall()
    return [dict(r) for r in rows]
