"""Structured clarification card builder grounded in real archive topics (zero fabricated options)."""
import re
import sqlite3
from typing import Dict, List


_BARE_TOPIC_RE = re.compile(r"^(长客会|大健康|美花|读书会|营养早餐)[？?！!。\s]*$")


_TOPIC_OPTION_TEMPLATES = {
    "读书会": ("读书会吸引新朋友", "读书会吸引新朋友的做法和案例"),
    "营养早餐": ("营养早餐社群互动", "营养早餐社群带动互动与留存的做法"),
    "骨干培养": ("培养骨干分担主持", "培养骨干接手社群主持和分担组织的做法"),
    "大健康": ("大健康社群运营与转化", "大健康社群运营与转化的可借鉴做法"),
    "美花": ("美花社群引流与活跃", "美花社群引流与提升活跃度的做法"),
    "长客会": ("长客会运营与留存", "长客会引流、活跃与留存的做法"),
}


def _available_topics(limit: int = 3) -> List[str]:
    from app.database import get_conn

    try:
        with get_conn() as conn:
            rows = conn.execute(
                """SELECT topic, COUNT(DISTINCT case_id) AS cnt
                   FROM evidence_topics
                   WHERE topic != '' AND topic IS NOT NULL
                   GROUP BY topic
                   ORDER BY cnt DESC, topic ASC
                   LIMIT ?""",
                (limit,),
            ).fetchall()
            return [str(r["topic"]).strip() for r in rows if r["topic"]]
    except (OSError, sqlite3.Error):
        return []


def _scope_prefix(hf: Dict) -> str:
    parts = [
        hf.get("city") or hf.get("city_tier"),
        hf.get("rank"),
    ]
    return "".join(str(p) for p in parts if p)


def _preserved_labels(hf: Dict) -> List[str]:
    labels = []
    for key in ("city", "city_tier", "rank", "topic"):
        val = hf.get(key)
        if val:
            labels.append(str(val))
    return labels


def build_clarify_card(diagnosis: Dict) -> Dict:
    """Return a single-question clarification card grounded in existing database topics.

    Following probe-before-option discipline: never invent unavailable topics when the database
    has no indexed topics; fall back to clean intent-direction choices and open input guidance.
    """
    hf = diagnosis.get("hard_filters") or {}
    topic = str(hf.get("topic") or "").strip()
    if not topic:
        m = _BARE_TOPIC_RE.match(str(diagnosis.get("query") or "").strip())
        if m:
            topic = m.group(1)
    scope = _scope_prefix(hf)
    preserved = _preserved_labels(hf)
    if topic and topic not in preserved:
        preserved = [*preserved, topic]
    options: List[Dict[str, str]] = []

    if topic:
        question = f"关于「{topic}」，您这次更想先看哪一类？"
        options = [
            {
                "label": f"看「{topic}」一线实操案例",
                "desc": "检索有正文依据的领导人做法与辅导步骤",
                "query": f"我想了解{scope}{topic}的一线实操做法和可借鉴案例",
            },
            {
                "label": f"诊断「{topic}」互动或转化卡点",
                "desc": "梳理 ABO 常见卡点、沟通问句与复盘重点",
                "query": f"如何辅导{scope}领导人解决{topic}互动与转化难题",
            },
            {
                "label": f"找「{topic}」配套 PPT 与活动物料",
                "desc": "在平台资料中查找可直接参考的课件与方案",
                "query": f"帮我找{topic}相关的活动方案、PPT 或邀请海报物料",
            },
        ]
    else:
        question = (
            f"已保留「{' · '.join(preserved)}」条件，您想重点看哪个业务方向？"
            if preserved
            else "为了帮您更准确地定位资料，请先确认您想解决的方向："
        )
        real_topics = _available_topics(limit=3)
        for t in real_topics:
            label, detail = _TOPIC_OPTION_TEMPLATES.get(t, (f"看「{t}」相关做法", f"{t}相关的一线案例做法"))
            options.append({
                "label": label,
                "desc": f"基于平台已收录的「{t}」主题案例",
                "query": f"想看{scope}{detail}",
            })
        if not options:
            options.append({
                "label": "看一线领导人实操案例与辅导建议",
                "desc": "查找可迁移的做法、辅导步骤与沟通话术",
                "query": f"请推荐{scope}社群引流与提升留存的实战案例做法",
            })
        options.append({
            "label": "找可直接使用的活动 PPT / 海报物料",
            "desc": "从平台内部资料中检索课件、海报与历史方案",
            "query": f"帮我找{topic or '社群活动'}相关的 PPT、海报或活动物料",
        })

    return {
        "title": "我先确认一下",
        "question": question,
        "preserved": preserved,
        "options": options[:4],
        "hint": "点击上方任一方向即可继续，或直接在下方输入具体卡点、城市与职级。",
    }


def render_clarify_markdown(card: Dict) -> str:
    """Render concise Markdown matching the structured clarify card for API & non-UI callers."""
    preserved = card.get("preserved") or []
    scope_note = f"（已保留条件：{' · '.join(preserved)}）" if preserved else ""
    lines = [
        f"> 核心结论：请先确认您想解决的业务方向{scope_note}，我会据此精准查找案例或资料。",
        "## 我先确认一下",
    ]
    for i, opt in enumerate(card.get("options") or [], 1):
        lines.append(f"{i}. **{opt['label']}**　{opt['desc']}")
    lines.append(card.get("hint") or "也可以补充城市、职级或具体业务卡点。")
    return "\n\n".join(lines)
