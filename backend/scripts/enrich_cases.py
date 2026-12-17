"""Rule-based enrichment of cases.city / city_tier / rank fields.

Runs against the existing cases table without touching segments/experiences,
so it is cheap to re-run after a build.
"""
import re

from app.database import get_conn
from app.rank import rank_to_idx


TITLE_CITY = re.compile(r"(?:AM赋能案例|ABO最佳实践案例)\s*[-－—]\s*(\S+?)群")


def extract_city(case_title: str, intro: str) -> str:
    m = TITLE_CITY.search(case_title or "")
    if m:
        return m.group(1)
    m = re.search(r"属地[：:]\s*([^\s，,。：]+)", intro or "")
    if m:
        return m.group(1).rstrip("群")
    return ""


def extract_city_tier(intro: str, applicable: str) -> str:
    m = re.search(r"城市级别[：:]\s*([一二三四五]+线城市)", intro or "")
    if m:
        return m.group(1)
    m = re.search(r"适用于([一二三四五]+线城市)", applicable or "")
    if m:
        return m.group(1)
    return ""


def extract_rank_current(intro: str) -> str:
    m = re.search(r"PF\d+职级[：:]\s*([^\s，,。]+)", intro or "")
    if m:
        return m.group(1)
    return ""


def extract_rank_highest(intro: str) -> str:
    m = re.search(r"曾达(?:最高)?职级[：:]\s*([^\s，,。]+)", intro or "")
    if m:
        return m.group(1)
    return ""


def main():
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, title, intro, article_title FROM cases"
        ).fetchall()
        updated = 0
        for r in rows:
            city = extract_city(r["title"] or "", r["intro"] or "")
            # 获奖集锦等标题不带城市，回退到从简介里的属地解析
            tier = extract_city_tier(r["intro"] or "", "")
            rank_cur = extract_rank_current(r["intro"] or "")
            rank_hig = extract_rank_highest(r["intro"] or "")
            rank_text = rank_cur or rank_hig
            idx = rank_to_idx(rank_text) if rank_text else None
            conn.execute(
                "UPDATE cases SET city=?, city_tier=?, rank_current=?, rank_idx=? WHERE id=?",
                (city, tier, rank_cur, idx or 0, r["id"]),
            )
            if city or tier or rank_cur:
                updated += 1
        conn.commit()
    print(f"enriched {updated}/{len(rows)} cases")


if __name__ == "__main__":
    main()
