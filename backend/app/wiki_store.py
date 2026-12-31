"""AM Copilot Wiki storage, frontmatter parsing, page lookup, and QA matching."""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.database import get_conn, get_db_path
from app.knowledge import TOPICS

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


def get_wiki_dir(wiki_dir: Optional[Path] = None) -> Path:
    if wiki_dir is not None:
        return Path(wiki_dir)
    return Path(get_db_path()).resolve().parent / "wiki"


def leader_slug(leader: str) -> str:
    digest = hashlib.sha1((leader or "").strip().encode("utf-8")).hexdigest()[:8]
    return f"leader-{digest}"


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp.{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def append_log(wiki_dir: Path, action: str, detail: str) -> None:
    wiki_dir.mkdir(parents=True, exist_ok=True)
    log_path = wiki_dir / "log.md"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    if not log_path.exists():
        header = "# AM Copilot Wiki 变更日志\n\n> 追加记录每次编译、增量刷新与 Lint 体检结果。\n\n"
        atomic_write(log_path, header)
    with log_path.open("a", encoding="utf-8") as fh:
        fh.write(f"- `[{stamp}]` **{action}** — {detail}\n")


def dump_frontmatter(meta: Dict[str, Any]) -> str:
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


def parse_page(raw: str) -> Tuple[Dict[str, Any], str]:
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


def page_path(wiki_dir: Path, kind: str, page_id: str) -> Path:
    sub = KIND_DIRS.get(kind)
    if not sub or not _PAGE_ID_RE.match(page_id):
        raise ValueError(f"Invalid wiki page target: {kind}/{page_id}")
    return wiki_dir / sub / f"{page_id}.md"


def iter_page_files(wiki_dir: Path) -> List[Tuple[str, Path]]:
    found: List[Tuple[str, Path]] = []
    for kind, sub in KIND_DIRS.items():
        folder = wiki_dir / sub
        if not folder.exists():
            continue
        for p in sorted(folder.glob("*.md")):
            if _PAGE_ID_RE.match(p.stem):
                found.append((kind, p))
    return found


def topic_meta_map() -> Dict[str, Tuple[str, str, str]]:
    out: Dict[str, Tuple[str, str, str]] = {}
    for topic, pid, title in PLAYBOOK_SPECS:
        out[topic] = ("playbook", pid, title)
    for topic, pid, title in CHALLENGE_SPECS:
        out[topic] = ("challenge", pid, title)
    return out


def summarize_body(body: str, fallback: str) -> str:
    for line in body.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("|") or s.startswith("---"):
            continue
        clean = re.sub(r"\*\*|`|\[\[|\]\]|\[CASE[A-Z0-9]+\]", "", s).lstrip("-•* ").strip()
        clean = re.sub(r"^(?:核心定位|一句话定位|当期档案画像)[：:]\s*", "", clean)
        if len(clean) >= 14:
            return clean[:110]
    return fallback[:110]


def list_wiki_pages(
    *,
    kind: Optional[str] = None,
    q: Optional[str] = None,
    wiki_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    target_dir = get_wiki_dir(wiki_dir)
    items: List[Dict[str, Any]] = []
    for p_kind, path in iter_page_files(target_dir):
        meta, body = parse_page(path.read_text(encoding="utf-8"))
        pid = meta.get("id") or path.stem
        entry = {
            "id": pid,
            "kind": meta.get("kind") or p_kind,
            "kind_label": KIND_LABELS.get(meta.get("kind") or p_kind, "方法论"),
            "title": meta.get("title") or pid,
            "topic": meta.get("topic") or "",
            "leader": meta.get("leader") or "",
            "summary": meta.get("summary") or summarize_body(body, ""),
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

    meta, body = parse_page(found_path.read_text(encoding="utf-8"))
    cited_ids = list(dict.fromkeys(_CASE_ID_RE.findall(body)))
    wikilink_names = list(dict.fromkeys(_WIKILINK_RE.findall(body)))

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

    from app.wiki_compiler import audit_wiki_page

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
        issues = audit_wiki_page(conn, pid, found_kind, meta, body, case_map, all_pages)

    return {
        "id": pid,
        "kind": meta.get("kind") or found_kind,
        "kind_label": KIND_LABELS.get(meta.get("kind") or found_kind, "方法论"),
        "title": meta.get("title") or pid,
        "topic": meta.get("topic") or "",
        "leader": meta.get("leader") or "",
        "summary": meta.get("summary") or summarize_body(body, ""),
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
    return "\n".join(kept)[:max_chars]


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
    files = iter_page_files(target_dir)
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
        meta, body = parse_page(path.read_text(encoding="utf-8"))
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
                    "summary": meta.get("summary") or summarize_body(body, ""),
                    "source_count": int(meta.get("source_count") or len(meta.get("source_cases") or [])),
                    "status": meta.get("status") or "verified",
                    "prompt_digest": _extract_prompt_digest(body),
                },
            ))

    scored.sort(key=lambda x: (-x[0], x[1]["id"]))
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
