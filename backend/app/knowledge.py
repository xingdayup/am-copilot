"""Compile a read-only-by-default evidence layer from locally supplied case archives."""
import json
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

from openpyxl import load_workbook

from app.config import get_settings
from app.rank import rank_to_idx


@lru_cache(maxsize=4)
def _load_terms(path, version):
    rows = {}
    wb = load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in wb:
            for row in sheet.iter_rows(min_row=2, values_only=True):
                term, kind, definition, _, category, status = [str(x or "").strip() for x in row[:6]]
                if status.lower() in {"n", "del"} or not definition or len(term) < 2:
                    continue
                definition = re.sub(r"^官方词\s*[:：]\s*", "", definition)
                mode = "expand" if kind in ("改写词", "改写", "错别字") and len(definition) <= 22 else "context"
                sensitive = "职级" in category or term in {"钻石", "助理", "主任", "总监", "转型"}
                pattern = re.escape(term)
                if term.isascii():
                    pattern = r"(?<![a-zA-Z0-9])" + pattern + r"(?![a-zA-Z0-9])"
                rows.setdefault(term.lower(), (re.compile(pattern, re.I), mode, definition, sensitive))
    finally:
        wb.close()
    return sorted(rows.values(), key=lambda x: -len(x[0].pattern))


def terminology(text):
    path = get_settings().data_dir / "黑话大表.xlsx"
    if not path.exists():
        return []
    hits, occupied = [], set()
    for pattern, mode, definition, sensitive in _load_terms(path, path.stat().st_mtime_ns):
        match = pattern.search(text)
        if not match or occupied.intersection(range(*match.span())):
            continue
        if sensitive and not re.search(r"职级|晋升|以下|以上|级别|低于|高于|领导人|伙伴|业绩|营销|市场", text):
            continue
        occupied.update(range(*match.span()))
        hits.append({"term": match.group(), "mode": mode, "meaning": definition[:130]})
    return hits[:6]


def names(row):
    try:
        items = json.loads(row["leaders"] or "[]")
    except ValueError:
        items = []
    return list(dict.fromkeys(x for x in [row["leader"], *items] if x))


def metadata(row):
    """Use the labelled profile of this leader only. Never infer rank from a highest-ever rank."""
    intro = row["intro"] or ""
    profiles = re.split(r"(?=(?:^|\n)\s*(?:领导人)?姓名[：:])", intro)
    profiles = [p for p in profiles if re.match(r"\s*(?:领导人)?姓名[：:]", p)]
    profile = intro
    if profiles:
        profile = next((p for p in profiles if row["leader"] and row["leader"] in p.strip().splitlines()[0]), "")
        if not profile and len(profiles) == 1 and not row["leader"]:
            profile = profiles[0]

    def field(pattern, source):
        m = re.search(pattern, source)
        return m[1].strip() if m else ""

    city = field(r"属地[：:]\s*([^\s，,。：（(]+)", profile).removesuffix("群")
    city = city or field(r"(?:AM赋能案例|ABO最佳实践案例)\s*[-－—]\s*([\u4e00-\u9fff]{2,8})群", row["title"] or "")
    tier = field(r"城市级别[：:]\s*((?:新一|[一二三四五]+)线城市)", profile)
    tier = tier or field(r"属地[：:][^\n]+?[（(]((?:新一|[一二三四五]+)线城市)", profile)
    rank = field(r"PF\d+职级[：:]\s*([^\s，,。（(]+)", profile)
    return city, tier, rank, rank_to_idx(rank) or 0


NOISE = re.compile(r"视觉元素|图片中|品牌标识|提取码|访问口令|下载密码|https?://|背景为|左侧为|右侧为|图像元素|识别并记录|截图的|观察PDF|二维码|图片描述|版面布局|^[•*#\s\-]*板块[:：]\s*(?:主标题|副标题|底部|顶部|图片)|(?:\+?86)?1[3-9]\d{9}|@|联系方式|\.com\b")
META = re.compile(r"(?:其它信息|其他信息|案例标签|AM信息及联系方式|适用对象[：:])")


def clean_source(text, field):
    if field == "intro":
        text = META.split(text, 1)[0]
    return text


_SPAN_LIMIT = 150
_SENTENCE_END = re.compile(r"[。！？；!?;]")


def _line_spans(value):
    """Split on sentence ends first; only an overlong sentence falls back to a comma or hard cut."""
    start, size = 0, len(value)
    while start < size:
        stop, pos = None, start
        while pos < size:
            match = _SENTENCE_END.search(value, pos)
            end = match.end() if match else size
            if end - start > _SPAN_LIMIT:
                break
            stop, pos = end, end
            if end == size:
                break
        if stop is None:
            stop = min(start + _SPAN_LIMIT, size)
            if stop < size:
                cuts = [m.end() for m in re.finditer(r"[。！？；，!?;,]", value[start:stop]) if m.end() >= 65]
                if cuts:
                    stop = start + cuts[-1]
        yield start, stop
        start = stop


def passages(text, field):
    """Return contiguous original spans with stable offsets. Never join across removed lines."""
    text = clean_source(text or "", field)
    for line in re.finditer(r"[^\r\n]+", text):
        raw = line.group()
        value = raw.strip(" \t*#-•")
        if len(value) < 5 or NOISE.search(value) or re.match(r"^\[第\d+页\]$|^\[notes\]$|^(性别|年资|年龄|领导人姓名|曾达最高职级)[：:]", value):
            continue
        offset = line.start() + raw.index(value)
        for start, stop in _line_spans(value):
            chunk = value[start:stop]
            if len(chunk.strip()) >= 5:
                yield offset + start, chunk


# Topic names describe the source index. A topic hit by itself is never evidence of a practice.
TOPICS = {
    "引流": r"引流|进人|开口|招募|吸引新人|公域",
    "社群转化": r"转化|入会|成为会员|转介绍|转会员",
    "持续留存": r"留存|留人|续约|复购|持续陪伴",
    "社群活跃": r"活跃|互动|打卡|晒图|晒出",
    "骨干培养": r"KOC|骨干|班底|主理人|组长",
    "代际协作": r"二代|代际|年轻人|90后|九零后",
    "市场转型": r"转型|传统模式|传统市场|老市场",
    "读书会": r"读书会|共读",
    "营养早餐": r"营养早餐|早餐群",
    "长客会": r"长客会|长期顾客",
    "工具提效": r"企业微信|企微|数字化|工具",
    "健康焕龄": r"焕龄|抗衰",
}
ACTION = re.compile(r"通过|借助|组织|邀请|带动|建立|开展|引导|帮助|陪跑|打造|鼓励|安排|带领|设计|分享|跟进|坚持|推动|支持|培养|举办|制作|搭建|设置|转化|激发")


def compile_evidence(conn, case_id=None):
    """Idempotent transactional migration. Existing exact cards and embeddings are retained."""
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE INDEX IF NOT EXISTS seg_case ON segments(case_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS exp_case ON experiences(case_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS exp_seg ON experiences(segment_id)")
    conn.execute("""CREATE TABLE IF NOT EXISTS evidence_topics(
        case_id TEXT, field TEXT, offset INTEGER, topic TEXT, quote TEXT,
        PRIMARY KEY(case_id,field,offset,topic))""")
    conn.execute("DELETE FROM evidence_topics WHERE ? IS NULL OR case_id=?", (case_id, case_id))
    conn.execute("""DELETE FROM experiences WHERE NOT EXISTS (
        SELECT 1 FROM cases c JOIN segments s ON s.case_id=c.id
        WHERE c.id=experiences.case_id AND s.id=experiences.segment_id AND c.has_full_text=1
        AND length(trim(experiences.evidence_quote))>0
        AND instr(s.text,experiences.evidence_quote)>0 AND instr(c.content,experiences.evidence_quote)>0)""")
    count = 0
    for row in conn.execute("SELECT * FROM cases WHERE ? IS NULL OR id=? ORDER BY id", (case_id, case_id)).fetchall():
        cid = row["id"]
        if row["intro"]:
            conn.execute("UPDATE cases SET city=?,city_tier=?,rank_current=?,rank_idx=? WHERE id=?",
                         (*metadata(row), cid))
        existing = conn.execute("SELECT id FROM segments WHERE case_id=? LIMIT 1", (cid,)).fetchone()
        full = bool(row["has_full_text"])
        source = (row["content"] if full else row["intro"]) or ""
        if not source.strip():
            continue
        candidates = list(passages(source, "content" if full else "intro"))
        if not existing:
            # Search text can be cleaned. The detail reader always checks against the original.
            search = " ".join([row["title"] or "", clean_source(row["intro"] or "", "intro"),
                               *(q for _, q in candidates)])
            existing = conn.execute("""INSERT INTO segments(case_id,doc_type,segment_index,segment_title,text,search_text)
                VALUES (?,?,?,?,?,?)""", (cid, row["doc_type"] if full else "intro_only", "archive",
                                         row["title"], source, search))
            sid = existing.lastrowid
        else:
            sid = existing[0]
        if not full:
            continue
        highlights = {}
        for topic, pattern in TOPICS.items():
            matching = [(off, q) for off, q in candidates if len(q) >= 20 and ACTION.search(q)
                        and re.search(pattern, q, re.I) and not q.endswith(("?", "？"))]
            for off, q in matching:
                conn.execute("INSERT OR IGNORE INTO evidence_topics VALUES(?,?,?,?,?)", (cid, "content", off, topic, q))
            if matching:
                off, quote = max(matching, key=lambda p: (bool(re.search("通过|借助|引导|邀请|陪跑", p[1])), min(len(p[1]), 85)))
                highlights.setdefault(quote, topic)
        if conn.execute("SELECT 1 FROM experiences WHERE case_id=?", (cid,)).fetchone():
            continue
        for quote, topic in list(highlights.items())[:3]:
            hit = conn.execute("SELECT id FROM segments WHERE case_id=? AND instr(text,?)>0 LIMIT 1", (cid, quote)).fetchone()
            if not hit:
                continue
            conn.execute("""INSERT INTO experiences(segment_id,case_id,problem,insight,perspective,evidence_quote,confidence)
                VALUES(?,?,?,?,?,?,?)""", (hit[0], cid, topic, quote, "原文", quote, "extractive"))
            count += 1
    return count

