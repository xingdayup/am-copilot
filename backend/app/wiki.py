"""AM Copilot LLM Wiki: compiled methodology playbooks, challenge guides, and leader profiles.

Architecture principles:
- SQLite raw archives remain the single source of truth (verbatim offset evidence).
- Wiki Markdown files under `<db_dir>/wiki/` serve as a compiled methodology & navigation layer.
- Every page carries frontmatter metadata + `source_hash` for incremental freshness detection.
- All writes are atomic (temp file + replace) with append-only `log.md` and `index.md`.
- Deterministic field-level `lint_wiki()` validates case IDs, full-text grounding, wikilinks, and staleness.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import sqlite3
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.coaching import GUIDES, RISKS, guide_for
from app.config import get_settings
from app.database import get_conn, get_db_path
from app.knowledge import ACTION, TOPICS, clean_source, names, passages
from app.llm_client import chat_completion
from app.material_index import get_materials_for_cases, search_materials
from app.retrieval.archive import query_terms, read_passages

PLAYBOOK_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("读书会", "playbook-reading-club", "读书会社群运营方法论"),
    ("营养早餐", "playbook-breakfast", "营养早餐社群运营方法论"),
    ("长客会", "playbook-long-term", "长客会经营方法论"),
    ("健康焕龄", "playbook-healthy-aging", "健康焕龄社群方法论"),
    ("工具提效", "playbook-tools", "数字化与工具提效方法论"),
    ("大小群分层承接", "playbook-tiered-groups", "大群+小群分层承接方法论"),
    ("公域与视频号引流", "playbook-public-domain", "公域与视频号引流方法论"),
    ("产品体验与搭配", "playbook-product-experience", "产品体验与搭配切入方法论"),
    ("线下活动与打卡营", "playbook-events-bootcamp", "线下主题活动与打卡营方法论"),
)

CHALLENGE_SPECS: Tuple[Tuple[str, str, str], ...] = (
    ("骨干培养", "challenge-backbone", "骨干培养与带教攻坚指南"),
    ("社群转化", "challenge-conversion", "社群转化与会员承接指南"),
    ("社群活跃", "challenge-engagement", "社群活跃与破冰互动指南"),
    ("市场转型", "challenge-transformation", "传统市场转型破局指南"),
    ("引流", "challenge-acquisition", "新朋友引流与邀约指南"),
    ("持续留存", "challenge-retention", "老客陪伴与持续留存指南"),
    ("代际协作", "challenge-intergenerational", "代际协作与新生代融入指南"),
    ("低职级起步", "challenge-low-rank", "低职级（EM以下）起步实战指南"),
    ("下沉市场破局", "challenge-lower-tier-cities", "三四五线下沉市场破局指南"),
    ("新人邀约与跟进", "challenge-first-invite", "新朋友首次邀约与跟进指南"),
    ("AM属地赋能实战", "challenge-am-coaching", "AM 属地赋能与辅导实战指南"),
)

# Extended topic matchers for high-frequency AM methodology dimensions beyond knowledge.TOPICS
EXTENDED_TOPIC_RULES: Dict[str, Dict[str, Any]] = {
    "大小群分层承接": {
        "content_regex": r"大群|小群|大社群|小社群|分流|承接",
        "query_regex": r"大群|小群|大社群|小社群|分层|分流|承接",
    },
    "公域与视频号引流": {
        "content_regex": r"视频号|直播|公域|小红书|抖音|短视频",
        "query_regex": r"视频号|直播|公域|小红书|抖音|短视频|线上引流",
    },
    "产品体验与搭配": {
        "content_regex": r"体验|搭配|蛋白|钙|益生菌|维生素|倍力健|纽崔莱|雅姿|净水|皇后锅|体测",
        "query_regex": r"产品|搭配|钙片|蛋白|益生菌|维生素|倍力健|纽崔莱|雅姿|净水|皇后锅|体测|体验切入",
    },
    "线下活动与打卡营": {
        "content_regex": r"工作坊|沙龙|分享会|线下活动|主题活动|打卡营|21天|破冰",
        "query_regex": r"工作坊|沙龙|分享会|线下活动|主题活动|打卡营|21天|开营|破冰",
    },
    "低职级起步": {
        "content_regex": r"起步|新晋|主任|助理|小而美|从零",
        "query_regex": r"低职级|EM以下|营销经理以下|新晋|起步|初级|主任",
        "row_filter": lambda r: 1 <= int(r.get("rank_idx") or 0) <= 7,
    },
    "下沉市场破局": {
        "content_regex": r"三线|四线|五线|下沉|本地|熟人|县|小城市",
        "query_regex": r"三线|四线|五线|下沉|县域|小城市|二三线|三四线|四五线",
        "row_filter": lambda r: any(c in (r.get("city_tier") or "") for c in ("三", "四", "五")),
    },
    "新人邀约与跟进": {
        "content_regex": r"邀约|邀请|带一位|新朋友|回访|跟进|一对一",
        "query_regex": r"邀约|邀请|首次|新朋友|新人|回访|跟进|一对一",
    },
    "AM属地赋能实战": {
        "content_regex": r"AM赋能|属地|陪跑|复盘|共创|教练式|提问引导|辅导",
        "query_regex": r"\bAM\b|属地|辅导|赋能|陪跑|复盘|话术|沟通",
    },
}

KIND_DIRS = {
    "playbook": "playbooks",
    "challenge": "challenges",
    "leader": "leaders",
}

KIND_LABELS = {
    "playbook": "场景打法",
    "challenge": "卡点攻坚",
    "leader": "标杆人物",
}

_PAGE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,64}$")
_CASE_ID_RE = re.compile(r"\bCASE[A-Z0-9]{4,}\b")
_WIKILINK_RE = re.compile(r"\[\[([^\[\]\n]{1,60})\]\]")
_FORBIDDEN_CLAIM_RE = re.compile(r"https?://|(?<!\d)(?:\+?86)?1[3-9]\d{9}(?!\d)|百分百|保证有效|绝对成功|稳赚", re.I)

_ACTION_BUCKETS: Tuple[Tuple[str, str, str], ...] = (
    ("邀约破冰与拉新", "适合前期缺人、新朋友不敢开口的起步阶段", r"邀请|邀约|引流|拉新|新朋友|带一位|朋友圈|转介绍|破冰"),
    ("内容共创与打卡互动", "适合群里发消息没人接话、参与感偏弱的阶段", r"共读|领读|打卡|提问|分享|话题|晒出|体验|故事|备餐"),
    ("骨干轮值与团队带教", "适合领导人一人包办、需要培养班底的阶段", r"骨干|班委|轮流|轮值|接力|分工|培养|带教|主持人|演练|示范"),
    ("精细跟进与承接转化", "适合活动有热度但后续流失、转化偏慢的阶段", r"跟进|回访|陪伴|转化|入会|会员|复盘|留存|倾听|小群|分流"),
)

_PITFALL_RE = re.compile(r"误区|踩坑|教训|不足|困难|失败|冷场|流失|忽略|不要|避免|问题|卡点|尴尬|没效果|跟不上")

_WIKI_TOPIC_PROMPT = """你是安利属地战略导航顾问（AM）的方法论主编，负责将多份一线真实案例编译为一份结构清晰、口语易懂、可直接用于 AM 备课的 Markdown 方法论百科页。

严格纪律（违反任何一条即不合格）：
1. 只能基于提供的「真实原档素材」归纳方法论，严禁编造任何未提供的案例编号、人物姓名、城市、职级、数字或业绩承诺。
2. 文中提到的每条一线做法或避坑点，末尾必须用方括号标注对应原档编号，如 `[CASE000180]`，且只能引用「含正文」列表中的编号。
3. 严禁出现网址链接、手机号、微信号或夸大承诺（如“保证有效”“百分百”）。
4. 仅在自然相关时使用「可用内部双链」中的 `[[标题]]`（最多引用 3–5 处，不要自己发明不存在的双链）。
5. 语言自然精炼、站在「AM 辅导 ABO」视角，总字数控制在 850–1,450 字。

必须严格按以下 6 个二级标题输出纯 Markdown（不要输出 YAML 头部，不要包裹 ```markdown）：
# <页面标题>

## 1. 一句话定位与适用前提
## 2. 一线验证的核心打法流派
## 3. 按条件怎么选（职级与城市分层）
## 4. 高频卡点与避坑清单
## 5. AM 辅导切入问句与复盘重点
## 6. 关联原档与配套物料"""

_WIKI_LEADER_PROMPT = """你是安利属地战略导航顾问（AM）的方法论主编，负责将同一位标杆领导人散落在多份报告、访谈和研讨会中的真实实践，编译为一份清晰可查的「人物方法论档案页」。

严格纪律（违反任何一条即不合格）：
1. 严格区分「该领导人本人的真实做法」与「多人合辑中的其他人」，严禁张冠李戴或编造未在素材中出现的做法、数字、城市或职级。
2. 每条代表做法和避坑点末尾必须附对应原档编号 `[CASE000xxx]`（只能引用含正文案例）。
3. 严禁出现网址链接、手机号或夸大承诺。
4. 仅在自然相关时使用「可用内部双链」中的 `[[标题]]`（最多 3–5 处）。
5. 总字数控制在 700–1,250 字，站在 AM 备课视角写清“什么情况下适合拿这位领导人的案例去辅导 ABO”。

必须严格按以下 5 个二级标题输出纯 Markdown（不要输出 YAML 头部，不要包裹 ```markdown）：
# <人物姓名> · 实践方法论档案

## 1. 档案画像与核心专长
## 2. 代表打法与关键动作
## 3. 可迁移场景与适用对象
## 4. AM 引用该案例的辅导建议
## 5. 关联原档与跨主题索引"""


def get_wiki_dir(wiki_dir: Optional[Path] = None) -> Path:
    if wiki_dir is not None:
        return Path(wiki_dir)
    return Path(get_db_path()).resolve().parent / "wiki"


def leader_slug(leader: str) -> str:
    digest = hashlib.sha1((leader or "").strip().encode("utf-8")).hexdigest()[:8]
    return f"leader-{digest}"


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _append_log(wiki_dir: Path, action: str, detail: str) -> None:
    wiki_dir.mkdir(parents=True, exist_ok=True)
    log_path = wiki_dir / "log.md"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if not log_path.exists():
        header = "# AM Copilot Wiki 变更日志\n\n> 追加记录每次编译、增量刷新与 Lint 体检结果。\n\n"
        _atomic_write(log_path, header)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(f"- `[{stamp}]` **{action}** — {detail}\n")


def _dump_frontmatter(meta: Dict[str, Any]) -> str:
    lines = ["---"]
    for key, value in meta.items():
        if isinstance(value, (list, dict, bool)) or value is None:
            lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
        elif isinstance(value, (int, float)):
            lines.append(f"{key}: {value}")
        else:
            lines.append(f"{key}: {json.dumps(str(value), ensure_ascii=False)}")
    lines.append("---")
    return "\n".join(lines)


def _parse_page(raw: str) -> Tuple[Dict[str, Any], str]:
    text = (raw or "").lstrip("\ufeff")
    if not text.startswith("---\n") and not text.startswith("---\r\n"):
        return {}, text.strip()
    lines = text.splitlines()
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}, text.strip()
    meta: Dict[str, Any] = {}
    for line in lines[1:end_idx]:
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        key = k.strip()
        val_raw = v.strip()
        if not key:
            continue
        try:
            meta[key] = json.loads(val_raw)
        except Exception:
            meta[key] = val_raw.strip("\"'")
    body = "\n".join(lines[end_idx + 1 :]).strip()
    return meta, body


def _page_path(wiki_dir: Path, kind: str, page_id: str) -> Path:
    sub = KIND_DIRS.get(kind)
    if not sub or not _PAGE_ID_RE.match(page_id):
        raise ValueError(f"Invalid wiki page target: {kind}/{page_id}")
    return wiki_dir / sub / f"{page_id}.md"


def _iter_page_files(wiki_dir: Path) -> List[Tuple[str, Path]]:
    found: List[Tuple[str, Path]] = []
    for kind, sub in KIND_DIRS.items():
        folder = wiki_dir / sub
        if not folder.exists():
            continue
        for p in sorted(folder.glob("*.md")):
            if _PAGE_ID_RE.match(p.stem):
                found.append((kind, p))
    return found


def _topic_meta_map() -> Dict[str, Tuple[str, str, str]]:
    out: Dict[str, Tuple[str, str, str]] = {}
    for topic, pid, title in PLAYBOOK_SPECS:
        out[topic] = ("playbook", pid, title)
    for topic, pid, title in CHALLENGE_SPECS:
        out[topic] = ("challenge", pid, title)
    return out


def _match_extended_topic_rows(all_full_rows: List[dict], topic: str) -> List[dict]:
    rule = EXTENDED_TOPIC_RULES.get(topic)
    if not rule:
        return []
    row_filter = rule.get("row_filter")
    pat = re.compile(rule["content_regex"], re.I)
    scored: List[Tuple[int, int, dict]] = []
    for r in all_full_rows:
        if row_filter and not row_filter(r):
            continue
        blob = (r.get("title") or "") + "\n" + (r.get("content") or "")
        hits = len(pat.findall(blob))
        if row_filter or hits >= 2:
            scored.append((hits, len(r.get("content") or ""), r))
    scored.sort(key=lambda x: (-x[0], -x[1], x[2]["id"]))
    return [r for _, _, r in scored]


def discover_targets(conn: sqlite3.Connection, max_leaders: int = 40) -> List[Dict[str, Any]]:
    """Discover all eligible playbook, challenge, and multi-case leader targets in SQLite."""
    total_cases = conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
    has_et = bool(
        conn.execute("SELECT 1 FROM sqlite_master WHERE name='evidence_topics'").fetchone()
    )
    topic_counts: Dict[str, int] = {}
    if has_et:
        for row in conn.execute(
            """SELECT t.topic, COUNT(DISTINCT t.case_id) AS cnt
               FROM evidence_topics t
               JOIN cases c ON c.id = t.case_id
               WHERE c.has_full_text = 1
               GROUP BY t.topic"""
        ):
            topic_counts[row["topic"]] = row["cnt"]

    full_rows = [
        dict(r)
        for r in conn.execute("SELECT id, title, intro, content, city_tier, rank_idx FROM cases WHERE has_full_text = 1")
    ]
    # Fallback regex check if evidence_topics isn't populated yet
    if not topic_counts and full_rows:
        for topic, regex in TOPICS.items():
            pat = re.compile(regex, re.I)
            cnt = sum(
                1 for r in full_rows if pat.search((r["title"] or "") + "\n" + (r["content"] or ""))
            )
            if cnt:
                topic_counts[topic] = cnt

    # Extended high-frequency methodology pages (require >= 3 cases on real corpora, >= 2 on tiny sample DBs)
    min_ext = 3 if total_cases >= 20 else 2
    for ext_topic in EXTENDED_TOPIC_RULES:
        matched_ext = _match_extended_topic_rows(full_rows, ext_topic)
        if len(matched_ext) >= min_ext:
            topic_counts[ext_topic] = len(matched_ext)

    targets: List[Dict[str, Any]] = []
    for topic, pid, title in PLAYBOOK_SPECS:
        if topic_counts.get(topic, 0) > 0:
            targets.append({
                "id": pid,
                "kind": "playbook",
                "topic": topic,
                "leader": "",
                "title": title,
                "case_count": topic_counts[topic],
            })
    for topic, pid, title in CHALLENGE_SPECS:
        if topic_counts.get(topic, 0) > 0:
            targets.append({
                "id": pid,
                "kind": "challenge",
                "topic": topic,
                "leader": "",
                "title": title,
                "case_count": topic_counts[topic],
            })

    # Discover high-signal leaders with multiple full-text cases (or >=1 in tiny sample/test DBs)
    min_leader_cases = 3 if total_cases >= 20 else 1
    leader_cases: Dict[str, set] = {}
    for row in conn.execute("SELECT id, leader, leaders, has_full_text FROM cases WHERE has_full_text = 1"):
        for person in names(row):
            clean = (person or "").strip()
            if re.fullmatch(r"[\u4e00-\u9fff]{2,4}", clean) and clean != "未署名":
                leader_cases.setdefault(clean, set()).add(row["id"])

    ranked_leaders = sorted(
        ((person, len(cids)) for person, cids in leader_cases.items() if len(cids) >= min_leader_cases),
        key=lambda x: (-x[1], x[0]),
    )[:max_leaders]
    for person, cnt in ranked_leaders:
        targets.append({
            "id": leader_slug(person),
            "kind": "leader",
            "topic": "",
            "leader": person,
            "title": f"{person} · 实践方法论档案",
            "case_count": cnt,
        })
    return targets


def _extract_case_excerpts(row: dict, topic_regex: str, limit: int = 3) -> List[str]:
    content = row.get("content") or ""
    if not content:
        return []
    pat = re.compile(topic_regex, re.I) if topic_regex else None
    scored: List[Tuple[float, str]] = []
    for _, quote in passages(content, "content"):
        if len(quote) < 18 or quote.endswith(("?", "？")):
            continue
        score = 0.0
        if pat and pat.search(quote):
            score += 4.0
        if ACTION.search(quote):
            score += 2.5
        if _PITFALL_RE.search(quote):
            score += 1.5
        if score <= 0:
            continue
        score += min(len(quote), 120) / 120.0
        scored.append((score, quote))
    scored.sort(key=lambda x: -x[0])
    out: List[str] = []
    for _, q in scored:
        if q not in out:
            out.append(q)
        if len(out) >= limit:
            break
    return out


def _compute_source_hash(case_rows: List[dict], material_ids: List[str]) -> str:
    payload = [
        {
            "id": r["id"],
            "title": r.get("title") or "",
            "city_tier": r.get("city_tier") or "",
            "rank_current": r.get("rank_current") or "",
            "has_full_text": int(bool(r.get("has_full_text"))),
            "len": len(r.get("content") or r.get("intro") or ""),
        }
        for r in sorted(case_rows, key=lambda x: x["id"])
    ]
    blob = json.dumps({"cases": payload, "materials": sorted(set(material_ids))}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def _collect_topic_bundle(conn: sqlite3.Connection, topic: str, max_cases: int = 16) -> Dict[str, Any]:
    ext_rule = EXTENDED_TOPIC_RULES.get(topic)
    regex = ext_rule["content_regex"] if ext_rule else TOPICS.get(topic, re.escape(topic))
    has_et = bool(conn.execute("SELECT 1 FROM sqlite_master WHERE name='evidence_topics'").fetchone())
    full_rows: List[dict] = []
    if ext_rule:
        all_rows = [dict(r) for r in conn.execute("SELECT * FROM cases WHERE has_full_text = 1 ORDER BY id")]
        full_rows = _match_extended_topic_rows(all_rows, topic)
    elif has_et:
        rows = conn.execute(
            """SELECT c.*, COUNT(t.rowid) AS topic_hits
               FROM cases c
               JOIN evidence_topics t ON t.case_id = c.id
               WHERE t.topic = ? AND c.has_full_text = 1
               GROUP BY c.id
               ORDER BY topic_hits DESC, length(c.content) DESC, c.id ASC""",
            (topic,),
        ).fetchall()
        full_rows = [dict(r) for r in rows]

    if not full_rows and not ext_rule:
        pat = re.compile(regex, re.I)
        all_rows = [dict(r) for r in conn.execute("SELECT * FROM cases WHERE has_full_text = 1 ORDER BY id")]
        full_rows = [
            r for r in all_rows if pat.search((r.get("title") or "") + "\n" + (r.get("content") or ""))
        ]

    # Count total matching full-text cases for stats, cap sample sent to compiler
    total_full_text = len(full_rows)
    selected_rows = full_rows[:max_cases]

    # Preload verified experiences for these cases
    exp_by_case: Dict[str, List[str]] = {}
    if selected_rows:
        ids = [r["id"] for r in selected_rows]
        for er in conn.execute(
            f"SELECT case_id, evidence_quote FROM experiences WHERE case_id IN ({','.join('?' * len(ids))})",
            ids,
        ):
            q = (er["evidence_quote"] or "").strip()
            if q:
                exp_by_case.setdefault(er["case_id"], []).append(q)

    # Co-occurring topics for cross-linking
    co_topics = Counter()
    if has_et and full_rows:
        ids = [r["id"] for r in full_rows[:40]]
        for tr in conn.execute(
            f"SELECT topic, COUNT(DISTINCT case_id) AS cnt FROM evidence_topics "
            f"WHERE case_id IN ({','.join('?' * len(ids))}) AND topic != ? GROUP BY topic ORDER BY cnt DESC",
            ids + [topic],
        ):
            co_topics[tr["topic"]] = tr["cnt"]

    entries = []
    for r in selected_rows:
        quotes = []
        for q in exp_by_case.get(r["id"], []):
            if re.search(regex, q, re.I) and q not in quotes:
                quotes.append(q)
            if len(quotes) >= 2:
                break
        if len(quotes) < 3:
            for q in _extract_case_excerpts(r, regex, limit=3):
                if q not in quotes:
                    quotes.append(q)
                if len(quotes) >= 3:
                    break
        entries.append({
            "case_id": r["id"],
            "title": r.get("title") or r["id"],
            "leader": r.get("leader") or "未署名",
            "city": r.get("city") or "",
            "city_tier": r.get("city_tier") or "",
            "rank_current": r.get("rank_current") or "",
            "rank_idx": int(r.get("rank_idx") or 0),
            "quotes": quotes,
        })

    # Materials linked to cases or matching topic
    linked_mats = get_materials_for_cases([r["id"] for r in selected_rows[:10]]) if selected_rows else []
    searched_mats = search_materials(topic, limit=4)
    materials: List[Dict[str, str]] = []
    seen_aid = set()
    for m in linked_mats + searched_mats:
        aid = str(m.get("article_id") or "")
        title = (m.get("material_title") or m.get("title") or "").strip()
        if not aid or aid in seen_aid or not title:
            continue
        seen_aid.add(aid)
        materials.append({"article_id": aid, "title": title})
        if len(materials) >= 5:
            break

    source_hash = _compute_source_hash(full_rows, [m["article_id"] for m in materials])
    return {
        "kind": "playbook" if any(t == topic for t, _, _ in PLAYBOOK_SPECS) else "challenge",
        "topic": topic,
        "total_full_text": total_full_text,
        "all_case_ids": [r["id"] for r in full_rows],
        "entries": entries,
        "co_topics": [t for t, _ in co_topics.most_common(4)],
        "materials": materials,
        "source_hash": source_hash,
    }


def _collect_leader_bundle(conn: sqlite3.Connection, leader: str, max_cases: int = 12) -> Dict[str, Any]:
    all_rows = [dict(r) for r in conn.execute("SELECT * FROM cases ORDER BY has_full_text DESC, id ASC")]
    matched = [r for r in all_rows if leader in names(r)]
    full_rows = [r for r in matched if r.get("has_full_text")]
    intro_rows = [r for r in matched if not r.get("has_full_text")]

    # Pick cleanest profile attributes
    city = next((r["city"] for r in matched if r.get("city")), "")
    city_tier = next((r["city_tier"] for r in matched if r.get("city_tier")), "")
    rank_current = next((r["rank_current"] for r in matched if r.get("rank_current")), "")
    rank_idx = next((int(r["rank_idx"]) for r in matched if r.get("rank_idx")), 0)

    has_et = bool(conn.execute("SELECT 1 FROM sqlite_master WHERE name='evidence_topics'").fetchone())
    leader_topics: List[str] = []
    if has_et and full_rows:
        ids = [r["id"] for r in full_rows]
        leader_topics = [
            r["topic"]
            for r in conn.execute(
                f"SELECT topic, COUNT(*) AS cnt FROM evidence_topics WHERE case_id IN ({','.join('?' * len(ids))}) "
                f"GROUP BY topic ORDER BY cnt DESC LIMIT 4",
                ids,
            )
        ]

    entries = []
    weights = query_terms(" ".join(leader_topics) or "社群 运营 做法")
    for r in full_rows[:max_cases]:
        row_copy = dict(r, members=names(r))
        spans = read_passages(row_copy, " ".join(leader_topics) or leader, weights, subject=leader, limit=3)
        quotes = [s["evidence_quote"] for s in spans if s["field"] == "content"]
        if not quotes:
            quotes = _extract_case_excerpts(r, "", limit=2)
        entries.append({
            "case_id": r["id"],
            "title": r.get("title") or r["id"],
            "doc_type": r.get("doc_type") or "",
            "is_joint": len(row_copy["members"]) > 1,
            "quotes": quotes[:3],
        })

    linked_mats = get_materials_for_cases([r["id"] for r in full_rows[:8]]) if full_rows else []
    materials = []
    seen_aid = set()
    for m in linked_mats:
        aid = str(m.get("article_id") or "")
        title = (m.get("title") or m.get("material_title") or "").strip()
        if aid and aid not in seen_aid and title:
            seen_aid.add(aid)
            materials.append({"article_id": aid, "title": title})
            if len(materials) >= 4:
                break

    source_hash = _compute_source_hash(full_rows, [m["article_id"] for m in materials])
    return {
        "kind": "leader",
        "leader": leader,
        "city": city,
        "city_tier": city_tier,
        "rank_current": rank_current,
        "rank_idx": rank_idx,
        "total_cases": len(matched),
        "total_full_text": len(full_rows),
        "intro_only_ids": [r["id"] for r in intro_rows],
        "all_case_ids": [r["id"] for r in full_rows],
        "topics": leader_topics,
        "entries": entries,
        "materials": materials,
        "source_hash": source_hash,
    }


def _short_quote(text: str, limit: int = 86) -> str:
    s = re.sub(r"\s+", " ", (text or "")).strip()
    if len(s) <= limit:
        return s
    return s[: limit - 1].rstrip("，,、；; ") + "…"


def _render_extractive_topic_md(title: str, bundle: Dict[str, Any], available_links: Dict[str, str]) -> Tuple[str, str]:
    topic = bundle["topic"]
    entries = bundle["entries"]
    guide = guide_for(topic, [{"evidence_quote": q} for e in entries for q in e["quotes"][:1]])

    # Group quotes into up to 4 frontline pattern buckets
    buckets: List[Tuple[str, str, List[Tuple[str, str]]]] = []
    used_quotes = set()
    for label, fit, pattern in _ACTION_BUCKETS:
        pat = re.compile(pattern)
        hits: List[Tuple[str, str]] = []
        seen_cids = set()
        for e in entries:
            for q in e["quotes"]:
                if q in used_quotes or e["case_id"] in seen_cids:
                    continue
                if pat.search(q):
                    hits.append((e["case_id"], q))
                    used_quotes.add(q)
                    seen_cids.add(e["case_id"])
                    break
            if len(hits) >= 2:
                break
        if hits:
            buckets.append((label, fit, hits))

    if not buckets:
        fallback_hits = [(e["case_id"], e["quotes"][0]) for e in entries[:4] if e["quotes"]]
        if fallback_hits:
            buckets.append(("一线实操要点", "来自库内含正文的代表性实践案例", fallback_hits))

    # Stratification table
    low_cases = [e for e in entries if 1 <= e["rank_idx"] <= 7]
    high_cases = [e for e in entries if e["rank_idx"] >= 8]
    tier_counts = Counter(e["city_tier"] for e in entries if e["city_tier"])
    top_tiers = "、".join(t for t, _ in tier_counts.most_common(3)) or "多线级市场均有覆盖"

    # Pitfalls
    pitfalls: List[Tuple[str, str]] = []
    for e in entries:
        for q in e["quotes"]:
            if _PITFALL_RE.search(q):
                pitfalls.append((e["case_id"], q))
                break
        if len(pitfalls) >= 3:
            break

    # Cross-links
    link_titles = [available_links[t] for t in bundle["co_topics"] if t in available_links][:4]

    summary = f"汇总 {bundle['total_full_text']} 份「{topic}」含正文案例，提炼一线打法流派、职级城市适配与 AM 辅导话术。"
    lines = [
        f"# {title}",
        "",
        "## 1. 一句话定位与适用前提",
        f"- **核心定位**：{guide.focus}",
        f"- **素材覆盖**：基于库内 **{bundle['total_full_text']} 份含正文原档**归纳（主要覆盖：{top_tiers}），适合 AM 在辅导围绕「{topic}」起盘或破局的 ABO 时快速对齐思路。",
    ]
    if link_titles:
        lines.append("- **常联动主题**：" + " · ".join(f"[[{lt}]]" for lt in link_titles))

    lines.extend(["", "## 2. 一线验证的核心打法流派"])
    for idx, (label, fit, hits) in enumerate(buckets[:4], 1):
        lines.append(f"### 流派 {idx}：{label}（{fit}）")
        for cid, q in hits:
            lines.append(f"- {_short_quote(q, 80)} [{cid}]")

    lines.extend([
        "",
        "## 3. 按条件怎么选（职级与城市分层）",
        "| 适用对象 / 市场条件 | 推荐切入思路 | 代表原档 |",
        "| --- | --- | --- |",
    ])
    if low_cases:
        refs = " ".join(f"[{e['case_id']}]" for e in low_cases[:3])
        lines.append(f"| EM 以下起步团队（1–7 级） | 从轻门槛单点动作切入，先跑通一次可复制的小闭环 | {refs} |")
    if high_cases:
        refs = " ".join(f"[{e['case_id']}]" for e in high_cases[:3])
        lines.append(f"| EM 及以上成熟团队（8 级+） | 强化骨干轮值、分级承接与跨社群联动提效 | {refs} |")
    if not low_cases and not high_cases:
        refs = " ".join(f"[{e['case_id']}]" for e in entries[:3])
        lines.append(f"| 通用一线团队 | 先核对本地人手与节奏，优先复刻单个高响应环节 | {refs} |")
    lines.append(
        f"| 城市线级参考（{top_tiers}） | 优先对照相近线级档案核实获客渠道与到场节奏 | "
        + " ".join(f"[{e['case_id']}]" for e in entries[:3])
        + " |"
    )

    lines.extend(["", "## 4. 高频卡点与避坑清单"])
    if pitfalls:
        for cid, q in pitfalls:
            lines.append(f"- **一线反馈提醒**：{_short_quote(q, 90)} [{cid}]")
    else:
        lines.append(f"- **辅导避坑原则**：{RISKS.check}")
    lines.append(f"- **落地核对提醒**：{RISKS.follow}")

    lines.extend([
        "",
        "## 5. AM 辅导切入问句与复盘重点",
        f"- **可以这样问 ABO**：{guide.opening}",
        f"- **现场演练建议**：{guide.practice}",
        f"- **下次复盘重点**：{guide.review}",
        "",
        "## 6. 关联原档与配套物料",
    ])
    for e in entries[:6]:
        meta_bits = " · ".join(x for x in (e["leader"], e["city_tier"] or e["city"], e["rank_current"]) if x)
        suffix = f"（{meta_bits}）" if meta_bits else ""
        lines.append(f"- [{e['case_id']}] {e['title']}{suffix}")
    if bundle["materials"]:
        lines.append("")
        lines.append("**配套内部物料线索**：")
        for m in bundle["materials"]:
            lines.append(f"- `[CMS {m['article_id']}]` {m['title']}")

    return "\n".join(lines).strip(), summary


def _render_extractive_leader_md(title: str, bundle: Dict[str, Any], available_links: Dict[str, str]) -> Tuple[str, str]:
    leader = bundle["leader"]
    profile_parts = [x for x in (bundle["city"], bundle["city_tier"], bundle["rank_current"]) if x]
    profile_str = " · ".join(profile_parts) if profile_parts else "档案未完整标注属地/职级"
    topic_links = [f"[[{available_links[t]}]]" for t in bundle["topics"] if t in available_links]
    topic_label = "、".join(bundle["topics"][:3]) or "社群经营"
    summary = f"{leader}（{profile_str}），共收录 {bundle['total_full_text']} 份含正文原档，擅长{topic_label}。"

    lines = [
        f"# {title}",
        "",
        "## 1. 档案画像与核心专长",
        f"- **当期档案画像**：{profile_str}（仅采信档案明确标注信息，不推断未标注字段）。",
        f"- **收录规模**：共关联 **{bundle['total_cases']} 份原档**（其中含完整正文 **{bundle['total_full_text']} 份**）。",
        f"- **核心擅长主题**：{' · '.join(topic_links) if topic_links else topic_label}。",
        "",
        "## 2. 代表打法与关键动作",
    ]
    shown = 0
    for e in bundle["entries"]:
        for q in e["quotes"][:2]:
            joint_note = "（合辑个人片段）" if e["is_joint"] else ""
            lines.append(f"- {_short_quote(q, 96)}{joint_note} [{e['case_id']}]")
            shown += 1
        if shown >= 6:
            break
    if shown == 0 and bundle["entries"]:
        for e in bundle["entries"][:3]:
            lines.append(f"- 参见原档《{e['title']}》了解具体背景与实践过程 [{e['case_id']}]")

    guide = guide_for(topic_label, [])
    lines.extend([
        "",
        "## 3. 可迁移场景与适用对象",
        f"- **适合借鉴的 ABO**：正在推进「{topic_label}」、且市场条件与「{bundle['city_tier'] or bundle['city'] or '同类属地'}」相近的伙伴。",
        "- **复用边界**：多人研讨会/合辑类档案已按发言人锚定，正式辅导前建议点击编号核对原档上下文。",
        "",
        "## 4. AM 引用该案例的辅导建议",
        f"- **切入问句**：{guide.opening}",
        f"- **动作迁移**：先请 ABO 对照原档拆出 1 个本地就能试做的小动作，再约定下次复盘反馈。",
        f"- **复盘关注**：{guide.review}",
        "",
        "## 5. 关联原档与跨主题索引",
    ])
    for e in bundle["entries"]:
        tag = "合辑" if e["is_joint"] else "原档"
        lines.append(f"- [{e['case_id']}] {e['title']}（{tag}）")
    if bundle["intro_only_ids"]:
        lines.append(
            "- **另收录仅简介档案**（仅供背景线索，未用于提炼操作步骤）："
            + "、".join(bundle["intro_only_ids"][:5])
        )
    if bundle["materials"]:
        lines.append("")
        lines.append("**关联内部物料**：")
        for m in bundle["materials"]:
            lines.append(f"- `[CMS {m['article_id']}]` {m['title']}")

    return "\n".join(lines).strip(), summary


async def _compile_with_llm(
    target: Dict[str, Any],
    bundle: Dict[str, Any],
    available_links: Dict[str, str],
) -> Optional[str]:
    if not get_settings().online:
        return None
    kind = target["kind"]
    prompt = _WIKI_LEADER_PROMPT if kind == "leader" else _WIKI_TOPIC_PROMPT
    payload: Dict[str, Any] = {
        "page_title": target["title"],
        "kind": kind,
        "available_wikilinks": list(dict.fromkeys(available_links.values()))[:14],
        "allowed_full_text_cases": [e["case_id"] for e in bundle["entries"]],
        "materials": bundle["materials"],
    }
    if kind == "leader":
        payload.update({
            "leader": bundle["leader"],
            "profile": {
                "city": bundle["city"],
                "city_tier": bundle["city_tier"],
                "rank_current": bundle["rank_current"],
                "topics": bundle["topics"],
            },
            "sources": bundle["entries"][:10],
        })
    else:
        payload.update({
            "topic": bundle["topic"],
            "total_full_text_cases": bundle["total_full_text"],
            "co_topics": bundle["co_topics"],
            "sources": bundle["entries"][:14],
        })
    try:
        raw = await chat_completion(
            [
                {"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            json_mode=False,
            temperature=0.2,
        )
        text = (raw or "").strip()
        text = re.sub(r"^```(?:markdown|md)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
        if len(text) < 200 or "## " not in text:
            return None
        return text
    except Exception:
        return None


def _summarize_body(body: str, fallback: str) -> str:
    for line in body.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("|") or s.startswith("---"):
            continue
        clean = re.sub(r"\*\*|`|\[\[|\]\]|\[CASE[A-Z0-9]+\]", "", s).lstrip("-•* ").strip()
        clean = re.sub(r"^(?:核心定位|一句话定位|当期档案画像)[：:]\s*", "", clean)
        if len(clean) >= 14:
            return clean[:110]
    return fallback[:110]


def _lint_single_page(
    meta: Dict[str, Any],
    body: str,
    case_map: Dict[str, dict],
    known_link_targets: set,
    live_hash: Optional[str] = None,
) -> List[Dict[str, str]]:
    issues: List[Dict[str, str]] = []
    kind = meta.get("kind") or ""

    # 1. Required section structure & length bounds
    headings = [line.strip() for line in body.splitlines() if line.strip().startswith("## ")]
    min_sections = 4 if kind == "leader" else 5
    if len(headings) < min_sections:
        issues.append({
            "code": "missing_sections",
            "severity": "warning",
            "field": "body",
            "value": str(len(headings)),
            "message": f"二级结构章节不足（当前 {len(headings)} 个，建议至少 {min_sections} 个）",
            "suggestion": "按标准方法论模板补齐适用前提、核心打法、避坑清单与关联原档章节。",
        })
    if len(body) < 150:
        issues.append({
            "code": "too_short",
            "severity": "error",
            "field": "body",
            "value": str(len(body)),
            "message": "页面正文过短，不足以构成有效方法论",
            "suggestion": "重新编译该页面或确认库内是否有足够含正文案例。",
        })
    elif len(body) > 3200:
        issues.append({
            "code": "too_long",
            "severity": "warning",
            "field": "body",
            "value": str(len(body)),
            "message": f"页面正文偏长（{len(body)} 字），阅读负担较大",
            "suggestion": "提炼为 3–4 个流派并保持单页在 1,500 字以内。",
        })

    # 2. Validate every cited CASE ID against SQLite raw archive
    cited_ids = list(dict.fromkeys(_CASE_ID_RE.findall(body)))
    if not cited_ids:
        issues.append({
            "code": "no_citations",
            "severity": "error",
            "field": "citations",
            "value": "",
            "message": "正文缺少任何原档案例编号引用",
            "suggestion": "每条方法论做法末尾必须挂接 `[CASE000xxx]` 原档出处。",
        })
    # Identify operational sections (before final archive index section)
    op_body = re.split(r"\n##\s*(?:5\.|6\.)\s*关联原档", body, maxsplit=1)[0]
    op_cited = set(_CASE_ID_RE.findall(op_body))
    for cid in cited_ids:
        row = case_map.get(cid)
        if not row:
            issues.append({
                "code": "missing_case_id",
                "severity": "error",
                "field": "citations",
                "value": cid,
                "message": f"引用的案例编号 {cid} 在当前原档库中不存在",
                "suggestion": f"删除或重新核对 {cid}，确保仅引用 SQLite 中存在的案例编号。",
            })
        elif not row.get("has_full_text") and cid in op_cited:
            issues.append({
                "code": "intro_only_action",
                "severity": "error",
                "field": "citations",
                "value": cid,
                "message": f"操作打法正文误引了仅简介档案 {cid}（无正文不可推断步骤）",
                "suggestion": f"将 {cid} 移出操作流派正文，仅保留在背景索引处或替换为含正文案例。",
            })

    # 3. Validate internal wikilinks [[...]]
    for target_name in dict.fromkeys(_WIKILINK_RE.findall(body)):
        if target_name not in known_link_targets:
            issues.append({
                "code": "broken_wikilink",
                "severity": "warning",
                "field": "wikilinks",
                "value": target_name,
                "message": f"内部双链 [[{target_name}]] 未匹配到已有 Wiki 页面",
                "suggestion": "改为已编译的专题/人物页标题，或先编译对应目标页。",
            })

    # 4. Forbidden claims / PII / external links
    bad = _FORBIDDEN_CLAIM_RE.search(body)
    if bad:
        issues.append({
            "code": "forbidden_claim",
            "severity": "warning",
            "field": "body",
            "value": bad.group(0),
            "message": f"正文包含越界词、外链或联系方式（{bad.group(0)}）",
            "suggestion": "移除链接、手机号或绝对化承诺表述。",
        })

    # 5. Source freshness check
    recorded_hash = str(meta.get("source_hash") or "")
    if live_hash and recorded_hash and recorded_hash != live_hash:
        issues.append({
            "code": "stale_sources",
            "severity": "warning",
            "field": "source_hash",
            "value": recorded_hash,
            "message": "底层案例库已更新，当前 Wiki 页面内容可能落后于最新原档",
            "suggestion": "点击「增量刷新」重新编译该页以纳入新案例。",
        })

    return issues


def _rebuild_index_md(wiki_dir: Path, pages: List[Dict[str, Any]]) -> None:
    lines = [
        "# AM Copilot 方法论百科索引（index.md）",
        "",
        f"> 更新时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} · 共 {len(pages)} 篇方法论页 · 事实真源以 SQLite 原档为准。",
        "",
    ]
    for kind, heading in (
        ("playbook", "## 场景打法（Playbooks）"),
        ("challenge", "## 卡点攻坚（Challenges）"),
        ("leader", "## 标杆人物谱系（Leaders）"),
    ):
        group = [p for p in pages if p["kind"] == kind]
        if not group:
            continue
        lines.append(heading)
        lines.append("| 页面 ID | 标题 | 覆盖案例 | 状态 | 一句话摘要 |")
        lines.append("| --- | --- | ---: | --- | --- |")
        for p in group:
            status_cn = "已核验" if p["status"] == "verified" else "待核实"
            lines.append(
                f"| `{p['id']}` | [[{p['title']}]] | {p['source_count']} 份 | {status_cn} | {p['summary']} |"
            )
        lines.append("")
    _atomic_write(wiki_dir / "index.md", "\n".join(lines).strip() + "\n")


def _all_known_link_targets(targets: List[Dict[str, Any]], existing_pages: Optional[List[Dict[str, Any]]] = None) -> set:
    known = set()
    for t in targets:
        known.add(t["title"])
        known.add(t["id"])
        if t.get("topic"):
            known.add(t["topic"])
        if t.get("leader"):
            known.add(t["leader"])
    for p in existing_pages or []:
        if p.get("title"):
            known.add(p["title"])
        if p.get("id"):
            known.add(p["id"])
        if p.get("topic"):
            known.add(p["topic"])
        if p.get("leader"):
            known.add(p["leader"])
    return known


def _clean_llm_body(body: str, known_links: set, allowed_full_ids: set) -> str:
    """Normalize LLM-drafted Wiki body: keep valid links/IDs, soften dead wikilinks, strip hallucinated IDs."""
    text = re.sub(r"https?://\S+", "", body or "")
    text = re.sub(r"(?<!\d)(?:\+?86)?1[3-9]\d{9}(?!\d)", "", text)

    def _fix_link(m):
        name = m.group(1).strip()
        return m.group(0) if name in known_links else name

    text = _WIKILINK_RE.sub(_fix_link, text)

    def _fix_case(m):
        cid = m.group(0).strip("[]").upper()
        return m.group(0) if cid in allowed_full_ids else ""

    text = re.sub(r"\[CASE[A-Z0-9]{4,}\]", _fix_case, text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


async def compile_wiki(
    *,
    wiki_dir: Optional[Path] = None,
    use_llm: bool = True,
    force: bool = False,
    only_id: Optional[str] = None,
    max_leaders: int = 40,
    concurrency: int = 4,
    on_progress=None,
) -> Dict[str, Any]:
    """Compile missing or stale Wiki pages atomically (with bounded LLM concurrency), then run Lint."""
    target_dir = get_wiki_dir(wiki_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    with get_conn() as conn:
        targets = discover_targets(conn, max_leaders=max_leaders)
        case_map = {
            r["id"]: dict(r)
            for r in conn.execute("SELECT id, title, leader, city, city_tier, rank_current, has_full_text FROM cases")
        }
        available_links = {t["topic"]: t["title"] for t in targets if t.get("topic")}
        known_links = _all_known_link_targets(targets)

        if only_id:
            needle = only_id.strip()
            selected = [
                t for t in targets
                if needle in (t["id"], t.get("topic"), t.get("leader"), t["title"])
            ]
        else:
            selected = targets

        work_items: List[Tuple[Dict[str, Any], Path, Dict[str, Any]]] = []
        skipped_ids: List[str] = []
        for target in selected:
            kind = target["kind"]
            pid = target["id"]
            path = _page_path(target_dir, kind, pid)
            bundle = (
                _collect_leader_bundle(conn, target["leader"])
                if kind == "leader"
                else _collect_topic_bundle(conn, target["topic"])
            )
            if not force and path.exists():
                old_meta, _ = _parse_page(path.read_text(encoding="utf-8"))
                if old_meta.get("source_hash") == bundle["source_hash"] and (
                    not use_llm or old_meta.get("compiler") == "llm" or not get_settings().online
                ):
                    skipped_ids.append(pid)
                    continue
            work_items.append((target, path, bundle))

    sem = asyncio.Semaphore(max(1, int(concurrency)))
    compiled_ids: List[str] = []
    llm_count = 0
    extractive_count = 0
    done_counter = 0
    total_work = len(work_items)

    async def _compile_one(target: Dict[str, Any], path: Path, bundle: Dict[str, Any]):
        nonlocal llm_count, extractive_count, done_counter
        kind = target["kind"]
        pid = target["id"]
        fallback_md, fallback_summary = (
            _render_extractive_leader_md(target["title"], bundle, available_links)
            if kind == "leader"
            else _render_extractive_topic_md(target["title"], bundle, available_links)
        )
        compiler_mode = "extractive"
        body = None
        allowed_full_ids = {cid for cid in bundle["all_case_ids"] if case_map.get(cid, {}).get("has_full_text")}
        if use_llm and get_settings().online:
            async with sem:
                llm_body = await _compile_with_llm(target, bundle, available_links)
            if llm_body:
                cleaned_llm = _clean_llm_body(llm_body, known_links, allowed_full_ids)
                probe_issues = _lint_single_page(
                    {"kind": kind, "source_hash": bundle["source_hash"]},
                    cleaned_llm,
                    case_map,
                    known_links,
                    live_hash=bundle["source_hash"],
                )
                if not any(iss["severity"] == "error" for iss in probe_issues):
                    body = cleaned_llm
                    compiler_mode = "llm"

        if body is None:
            body = fallback_md
            compiler_mode = "extractive"

        summary = _summarize_body(body, fallback_summary)
        meta = {
            "id": pid,
            "kind": kind,
            "title": target["title"],
            "topic": target.get("topic") or "",
            "leader": target.get("leader") or "",
            "summary": summary,
            "source_cases": bundle["all_case_ids"][:40],
            "source_count": bundle["total_full_text"],
            "materials": [m["article_id"] for m in bundle["materials"]],
            "source_hash": bundle["source_hash"],
            "compiler": compiler_mode,
            "status": "verified",
            "lint_warnings": [],
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }
        issues = _lint_single_page(meta, body, case_map, known_links, live_hash=bundle["source_hash"])
        meta["status"] = "needs_review" if issues else "verified"
        meta["lint_warnings"] = [iss["message"] for iss in issues]

        _atomic_write(path, _dump_frontmatter(meta) + "\n\n" + body.strip() + "\n")
        compiled_ids.append(pid)
        if compiler_mode == "llm":
            llm_count += 1
        else:
            extractive_count += 1
        done_counter += 1
        if on_progress:
            on_progress(done_counter, total_work, pid, target["title"], compiler_mode, meta["status"])

    if work_items:
        await asyncio.gather(*(_compile_one(t, p, b) for t, p, b in work_items))

    lint_report = lint_wiki(wiki_dir=target_dir, write_back=True)
    if compiled_ids:
        _append_log(
            target_dir,
            "compile",
            f"编译 {len(compiled_ids)} 页（LLM {llm_count} / 规则 {extractive_count}），跳过未变更 {len(skipped_ids)} 页；"
            f"核验通过 {lint_report['verified_count']}/{lint_report['total_pages']}",
        )
    return {
        "compiled": compiled_ids,
        "skipped": skipped_ids,
        "llm_count": llm_count,
        "extractive_count": extractive_count,
        "lint": lint_report,
    }


def lint_wiki(wiki_dir: Optional[Path] = None, write_back: bool = False) -> Dict[str, Any]:
    """Deterministically verify all compiled Wiki pages against SQLite raw archives."""
    target_dir = get_wiki_dir(wiki_dir)
    with get_conn() as conn:
        targets = discover_targets(conn)
        target_by_id = {t["id"]: t for t in targets}
        case_map = {
            r["id"]: dict(r)
            for r in conn.execute("SELECT id, title, leader, city, city_tier, rank_current, has_full_text FROM cases")
        }

        raw_pages: List[Tuple[str, Path, Dict[str, Any], str]] = []
        for kind, path in _iter_page_files(target_dir):
            meta, body = _parse_page(path.read_text(encoding="utf-8"))
            meta.setdefault("id", path.stem)
            meta.setdefault("kind", kind)
            raw_pages.append((kind, path, meta, body))

        known_links = _all_known_link_targets(targets, [m for _, _, m, _ in raw_pages])

        page_reports: List[Dict[str, Any]] = []
        index_rows: List[Dict[str, Any]] = []
        stale_count = 0
        verified_count = 0
        error_count = 0
        warning_count = 0

        for kind, path, meta, body in raw_pages:
            pid = meta["id"]
            live_hash = None
            if pid in target_by_id:
                t = target_by_id[pid]
                bundle = (
                    _collect_leader_bundle(conn, t["leader"])
                    if kind == "leader"
                    else _collect_topic_bundle(conn, t["topic"])
                )
                live_hash = bundle["source_hash"]

            issues = _lint_single_page(meta, body, case_map, known_links, live_hash=live_hash)
            has_error = any(i["severity"] == "error" for i in issues)
            has_stale = any(i["code"] == "stale_sources" for i in issues)
            status = "needs_review" if issues else "verified"
            if status == "verified":
                verified_count += 1
            if has_stale:
                stale_count += 1
            error_count += sum(1 for i in issues if i["severity"] == "error")
            warning_count += sum(1 for i in issues if i["severity"] == "warning")

            if write_back and (
                meta.get("status") != status or meta.get("lint_warnings") != [i["message"] for i in issues]
            ):
                meta["status"] = status
                meta["lint_warnings"] = [i["message"] for i in issues]
                _atomic_write(path, _dump_frontmatter(meta) + "\n\n" + body.strip() + "\n")

            page_reports.append({
                "id": pid,
                "kind": kind,
                "title": meta.get("title") or pid,
                "status": status,
                "stale": has_stale,
                "has_error": has_error,
                "issues": issues,
            })
            index_rows.append({
                "id": pid,
                "kind": kind,
                "title": meta.get("title") or pid,
                "topic": meta.get("topic") or "",
                "leader": meta.get("leader") or "",
                "summary": meta.get("summary") or "",
                "source_count": int(meta.get("source_count") or len(meta.get("source_cases") or [])),
                "status": status,
                "stale": has_stale,
                "compiler": meta.get("compiler") or "extractive",
                "updated_at": meta.get("updated_at") or "",
            })

    compiled_ids = {p["id"] for p in page_reports}
    missing_targets = [t for t in targets if t["id"] not in compiled_ids]
    if write_back and index_rows:
        _rebuild_index_md(target_dir, index_rows)

    return {
        "total_pages": len(page_reports),
        "verified_count": verified_count,
        "needs_review_count": len(page_reports) - verified_count,
        "stale_count": stale_count,
        "error_count": error_count,
        "warning_count": warning_count,
        "missing_targets": missing_targets,
        "pages": page_reports,
    }


def list_wiki_pages(
    *,
    kind: Optional[str] = None,
    q: Optional[str] = None,
    wiki_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    target_dir = get_wiki_dir(wiki_dir)
    items: List[Dict[str, Any]] = []
    for p_kind, path in _iter_page_files(target_dir):
        meta, body = _parse_page(path.read_text(encoding="utf-8"))
        pid = meta.get("id") or path.stem
        entry = {
            "id": pid,
            "kind": meta.get("kind") or p_kind,
            "kind_label": KIND_LABELS.get(meta.get("kind") or p_kind, "方法论"),
            "title": meta.get("title") or pid,
            "topic": meta.get("topic") or "",
            "leader": meta.get("leader") or "",
            "summary": meta.get("summary") or _summarize_body(body, ""),
            "source_count": int(meta.get("source_count") or len(meta.get("source_cases") or [])),
            "material_count": len(meta.get("materials") or []),
            "status": meta.get("status") or "verified",
            "lint_warnings": meta.get("lint_warnings") or [],
            "compiler": meta.get("compiler") or "extractive",
            "updated_at": meta.get("updated_at") or "",
        }
        items.append(entry)

    counts = Counter(i["kind"] for i in items)
    verified = sum(1 for i in items if i["status"] == "verified")
    filtered = items
    if kind and kind.strip():
        filtered = [i for i in filtered if i["kind"] == kind.strip()]
    if q and q.strip():
        needle = q.strip().lower()
        filtered = [
            i for i in filtered
            if needle in (i["title"] + " " + i["summary"] + " " + i["topic"] + " " + i["leader"]).lower()
        ]

    log_lines: List[str] = []
    log_path = target_dir / "log.md"
    if log_path.exists():
        log_lines = [
            line.lstrip("- ").strip()
            for line in log_path.read_text(encoding="utf-8").splitlines()
            if line.strip().startswith("- ")
        ][-12:][::-1]

    return {
        "total": len(filtered),
        "all_total": len(items),
        "verified_count": verified,
        "needs_review_count": len(items) - verified,
        "counts": {
            "playbook": counts.get("playbook", 0),
            "challenge": counts.get("challenge", 0),
            "leader": counts.get("leader", 0),
        },
        "items": filtered,
        "recent_logs": log_lines,
    }


def get_wiki_page(page_id: str, wiki_dir: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    pid = (page_id or "").strip()
    if not _PAGE_ID_RE.match(pid):
        return None
    target_dir = get_wiki_dir(wiki_dir)
    found_path = None
    found_kind = ""
    for kind, sub in KIND_DIRS.items():
        candidate = target_dir / sub / f"{pid}.md"
        if candidate.exists():
            found_path = candidate
            found_kind = kind
            break
    if not found_path:
        return None

    meta, body = _parse_page(found_path.read_text(encoding="utf-8"))
    cited_ids = list(dict.fromkeys(_CASE_ID_RE.findall(body)))
    wikilink_names = list(dict.fromkeys(_WIKILINK_RE.findall(body)))

    # Build title/topic/leader -> page_id map for clickable internal wikilinks
    all_pages = list_wiki_pages(wiki_dir=target_dir)["items"]
    link_map: Dict[str, Dict[str, str]] = {}
    for p in all_pages:
        info = {"id": p["id"], "title": p["title"], "kind": p["kind"]}
        link_map[p["title"]] = info
        link_map[p["id"]] = info
        if p["topic"]:
            link_map[p["topic"]] = info
        if p["leader"]:
            link_map[p["leader"]] = info

    resolved_links = {name: link_map[name] for name in wikilink_names if name in link_map}

    cited_cases: List[Dict[str, Any]] = []
    with get_conn() as conn:
        case_map = {
            r["id"]: dict(r)
            for r in conn.execute("SELECT id, title, leader, city, city_tier, rank_current, has_full_text FROM cases")
        }
        for cid in cited_ids:
            r = case_map.get(cid)
            if r:
                cited_cases.append({
                    "case_id": r["id"],
                    "title": r["title"] or r["id"],
                    "leader": r["leader"] or "",
                    "city": r["city"] or "",
                    "city_tier": r["city_tier"] or "",
                    "rank_current": r["rank_current"] or "",
                    "has_full_text": bool(r["has_full_text"]),
                })
        targets = discover_targets(conn)
        live_hash = None
        for t in targets:
            if t["id"] == pid:
                bundle = (
                    _collect_leader_bundle(conn, t["leader"])
                    if found_kind == "leader"
                    else _collect_topic_bundle(conn, t["topic"])
                )
                live_hash = bundle["source_hash"]
                break
        issues = _lint_single_page(meta, body, case_map, _all_known_link_targets(targets, all_pages), live_hash=live_hash)

    return {
        "id": pid,
        "kind": meta.get("kind") or found_kind,
        "kind_label": KIND_LABELS.get(meta.get("kind") or found_kind, "方法论"),
        "title": meta.get("title") or pid,
        "topic": meta.get("topic") or "",
        "leader": meta.get("leader") or "",
        "summary": meta.get("summary") or _summarize_body(body, ""),
        "source_count": int(meta.get("source_count") or len(meta.get("source_cases") or [])),
        "source_cases": meta.get("source_cases") or cited_ids,
        "materials": meta.get("materials") or [],
        "compiler": meta.get("compiler") or "extractive",
        "status": "needs_review" if issues else "verified",
        "stale": any(i["code"] == "stale_sources" for i in issues),
        "lint_issues": issues,
        "updated_at": meta.get("updated_at") or "",
        "body": body,
        "cited_cases": cited_cases,
        "resolved_links": resolved_links,
    }


async def refresh_wiki_for_case(case_id: str, *, use_llm: bool = False, wiki_dir: Optional[Path] = None) -> List[str]:
    """Incrementally update only Wiki pages affected by a newly ingested case."""
    target_dir = get_wiki_dir(wiki_dir)
    if not _iter_page_files(target_dir):
        return []
    cid = (case_id or "").strip().upper()
    affected_ids: List[str] = []
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM cases WHERE id = ?", (cid,)).fetchone()
        if not row or not row["has_full_text"]:
            return []
        row_dict = dict(row)
        topic_map = _topic_meta_map()
        text = (row_dict.get("title") or "") + "\n" + (row_dict.get("content") or "")
        for topic, regex in TOPICS.items():
            if re.search(regex, text, re.I) and topic in topic_map:
                affected_ids.append(topic_map[topic][1])
        for ext_topic, rule in EXTENDED_TOPIC_RULES.items():
            rf = rule.get("row_filter")
            if ext_topic in topic_map and (rf and rf(row_dict) or (not rf and re.search(rule["content_regex"], text, re.I))):
                affected_ids.append(topic_map[ext_topic][1])
        for person in names(row_dict):
            lid = leader_slug(person)
            if (target_dir / "leaders" / f"{lid}.md").exists():
                affected_ids.append(lid)

    updated: List[str] = []
    for pid in dict.fromkeys(affected_ids):
        res = await compile_wiki(wiki_dir=target_dir, use_llm=use_llm, force=True, only_id=pid)
        updated.extend(res["compiled"])
    if updated:
        _append_log(target_dir, "ingest", f"因新案例 {cid} 入库，增量刷新 {len(updated)} 页：{', '.join(updated)}")
    return updated


def _extract_prompt_digest(body: str, max_chars: int = 480) -> str:
    """Keep only high-signal framework & pattern bullets for optional LLM framing context."""
    kept: List[str] = []
    in_skip = False
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("## 6.") or s.startswith("## 5. 关联原档"):
            in_skip = True
        if in_skip or not s or s.startswith("# ") or s.startswith("| ---"):
            continue
        kept.append(s)
        if sum(len(x) for x in kept) >= max_chars:
            break
    text = "\n".join(kept)
    return text[:max_chars]


def match_wiki_pages(
    diagnosis: Dict[str, Any],
    retrieved_cases: Optional[List[Dict[str, Any]]] = None,
    *,
    limit: int = 2,
    wiki_dir: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Find up to `limit` relevant compiled Wiki pages for QA framing & further-reading cards."""
    intent = (diagnosis or {}).get("intent") or ""
    hf = (diagnosis or {}).get("hard_filters") or {}
    if intent in ("chat", "vague", "material") or hf.get("is_live_activity"):
        return []

    target_dir = get_wiki_dir(wiki_dir)
    files = _iter_page_files(target_dir)
    if not files:
        return []

    query = " ".join(
        part for part in (
            diagnosis.get("query") or "",
            hf.get("topic") or "",
            " ".join(diagnosis.get("core_problems") or []),
            " ".join(hf.get("compare") or []),
        )
        if part
    )
    people = set(hf.get("people") or [])
    if hf.get("person_name"):
        people.add(hf["person_name"])
    retrieved_ids = {c.get("case_id") for c in (retrieved_cases or []) if c.get("case_id")}

    scored: List[Tuple[float, Dict[str, Any]]] = []
    for kind, path in files:
        meta, body = _parse_page(path.read_text(encoding="utf-8"))
        pid = meta.get("id") or path.stem
        p_kind = meta.get("kind") or kind
        topic = meta.get("topic") or ""
        leader = meta.get("leader") or ""
        score = 0.0

        if p_kind == "leader":
            if leader and (leader in people or leader in query):
                score += 12.0
            elif leader and any(leader in (c.get("leader") or "") for c in (retrieved_cases or [])):
                score += 2.5
        else:
            ext_rule = EXTENDED_TOPIC_RULES.get(topic)
            regex = ext_rule["query_regex"] if ext_rule else TOPICS.get(topic)
            if topic and topic in query:
                score += 10.0
            elif regex and re.search(regex, query, re.I):
                score += 8.0
            overlap_cases = len(retrieved_ids & set(meta.get("source_cases") or []))
            if overlap_cases and intent in ("advise", "topic"):
                score += min(4.0, overlap_cases * 1.4)
            # Prefer playbook slightly ahead of challenge when tied on explicit query
            if score >= 8.0 and p_kind == "playbook":
                score += 0.5

        if score >= 2.5:
            scored.append((
                score,
                {
                    "id": pid,
                    "kind": p_kind,
                    "kind_label": KIND_LABELS.get(p_kind, "方法论"),
                    "title": meta.get("title") or pid,
                    "topic": topic,
                    "leader": leader,
                    "summary": meta.get("summary") or _summarize_body(body, ""),
                    "source_count": int(meta.get("source_count") or len(meta.get("source_cases") or [])),
                    "status": meta.get("status") or "verified",
                    "prompt_digest": _extract_prompt_digest(body),
                },
            ))

    scored.sort(key=lambda x: (-x[0], x[1]["id"]))
    # Prefer diversity across kinds when multiple match (e.g. 1 playbook + 1 challenge)
    picked: List[Dict[str, Any]] = []
    seen_ids = set()
    for _, item in scored:
        if item["id"] in seen_ids:
            continue
        if len(picked) == 1 and picked[0]["kind"] == item["kind"] and any(
            other["kind"] != picked[0]["kind"] and sc >= 7.0 for sc, other in scored if other["id"] not in seen_ids
        ):
            continue
        picked.append(item)
        seen_ids.add(item["id"])
        if len(picked) >= limit:
            break
    return picked
