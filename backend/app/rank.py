"""Amway rank ladder mapped from 职级排序.docx (21 levels, 1-based)."""

import re

RANK_ORDER = [
    "菁英创客",
    "营销助理",
    "营销主任",
    "高级营销主任",
    "助理营销经理",
    "创办人高级营销主任",
    "创办人助理营销经理",
    "营销经理",
    "创办人营销经理",
    "高级营销经理",
    "创办人高级营销经理",
    "营销总监",
    "创办人营销总监",
    "高级营销总监",
    "创办人高级营销总监",
    "资深营销总监",
    "创办人资深营销总监",
    "全球政策咨询委员",
    "全球政策创办人咨询委员",
    "全球政策资深咨询委员",
    "全球政策创办人资深咨询委员",
]

RANK_ABBR = {
    "SP": "营销助理",
    "GP": "营销主任",
    "DD": "高级营销主任",
    "SAP": "助理营销经理",
    "F.P": "创办人高级营销主任",
    "F.SAP": "创办人助理营销经理",
    "EM": "营销经理",
    "F.EM": "创办人营销经理",
    "DIA": "高级营销经理",
    "F.DIA": "创办人高级营销经理",
    "EDC": "营销总监",
    "F.EDC": "创办人营销总监",
    "D.DIA": "高级营销总监",
    "F.D.DIA": "创办人高级营销总监",
    "T.DIA": "资深营销总监",
    "F.T.DIA": "创办人资深营销总监",
    "CROWN": "全球政策咨询委员",
    "F.CROWN": "全球政策创办人咨询委员",
    "CA": "全球政策资深咨询委员",
    "F.CA": "全球政策创办人资深咨询委员",
}

# 常见口语/黑话
RANK_COLLOQUIAL = {
    "钻石": "高级营销经理",
    "小钻石": "营销经理",
    "双钻": "营销总监",
}

_NAME_TO_IDX = {name: i + 1 for i, name in enumerate(RANK_ORDER)}


def rank_to_idx(text: str) -> int | None:
    """Map a rank name/abbreviation to its 1-based index (e.g. 营销经理/EM → 8)."""
    if not text:
        return None
    text = str(text).strip()
    text = text.replace("新晋", "").strip()

    if text in _NAME_TO_IDX:
        return _NAME_TO_IDX[text]
    upper = text.upper().replace(" ", "")
    if upper in RANK_ABBR:
        return _NAME_TO_IDX[RANK_ABBR[upper]]
    if text in RANK_COLLOQUIAL:
        return _NAME_TO_IDX[RANK_COLLOQUIAL[text]]

    for name, idx in sorted(_NAME_TO_IDX.items(), key=lambda x: -len(x[0])):
        if name in text:
            return idx
    for abbr, name in sorted(RANK_ABBR.items(), key=lambda x: -len(x[0])):
        if re.search(r"(?<![A-Z0-9.])" + re.escape(abbr) + r"(?![A-Z0-9.])", upper):
            return _NAME_TO_IDX[name]
    return None


def parse_rank_filter(expr: str) -> tuple[int | None, int | None]:
    """Parse a natural rank constraint into an inclusive 1-based (min_idx, max_idx) range.

    Examples:
      "EM以下" -> (1, 7)
      "EM及以下" -> (1, 8)
      "EM以上" -> (8, 21)
      "低职级" -> (1, 7)
      "高职级" / "资深" -> (10, 21)
      "高级营销经理" -> (10, 10)
    """
    if not expr:
        return (None, None)
    s = str(expr).strip()
    if any(k in s for k in ("低职级", "新晋", "初级", "腰部以下")):
        return (1, 7)
    if any(k in s for k in ("高职级", "高层", "头部")):
        return (10, 21)

    idx = rank_to_idx(s)
    if idx is None:
        return (None, None)

    if "及以下" in s or "以内" in s or "<=" in s or "≤" in s:
        return (1, idx)
    if "以下" in s or "低于" in s or "<" in s:
        return (1, idx - 1)
    if "高于" in s or (">" in s and ">=" not in s):
        return (idx + 1, len(RANK_ORDER))
    if "以上" in s or ">=" in s or "≥" in s:
        return (idx, len(RANK_ORDER))
    return (idx, idx)
