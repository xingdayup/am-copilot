"""Shortlist independent archives, then read only matching evidence spans from SQLite."""
import math
import re
from collections import Counter
from functools import lru_cache

from app.database import get_conn, get_db_path
from app.knowledge import clean_source, names, passages
from app.normalize import tokenize_bigrams
from app.rank import parse_rank_filter
from app.retrieval.index import load_hybrid_index


FILLER = re.compile(
    r"请(?:问|帮我)?|麻烦|帮我|有没有|找一下|找几个|找找|一些|几个|一个|适合|相关|代表性|经典|推荐|参考|"
    r"领导人|老师|(?:优秀)?案例(?:分析)?|有什么|有哪些|什么|怎么|如何|怎样|为什么|进行|目前|哪些|"
    r"的时候|过程中|方面|提升|通过|针对|分享时|提到|具体|哪种|希望|需要|可以|业务|情况|比较|一下|"
    r"给我|想找|的问题|问题|谢谢|哪里|下载|介绍一下|查找|材料|物料|资源|课件|适用|的|以及|或者|"
    r"以下|以上|职级|(?:新一|[一二三四五]+)线(?:城市|市场)?|有没有|是否|我要|视频(?!号)|影片|海报|pptx?", re.I)
SYNONYMS = {"踩坑": "教训 失败 弯路 误区", "吸引": "引流", "引流": "进人 开口",
            "留存": "留人 陪伴", "转化": "转会员 入会", "年轻人": "青年 90后",
            "大社群": "大群", "小社群": "小群", "小群": "小社群", "大群": "大社群",
            "传统": "1.0 老市场", "企微": "企业微信", "分享": "晒出 晒单",
            "业绩数据": "同比 KPI 增长", "安二代": "二代 代际", "女性": "妈妈 姐妹",
            "业绩": "同比", "活跃度": "互动 打卡", "培育": "培养", "核心理念": "理念 价值观"}


def focus(text):
    return " ".join(re.findall(r"[\u4e00-\u9fff]{2,}|[a-zA-Z0-9.]{2,}", FILLER.sub(" ", text)))


def query_terms(text, terms=None, extra=""):
    core = focus(text)
    expand = " ".join(s["meaning"] for s in terms or [] if s["mode"] == "expand")
    related = " ".join(v for k, v in SYNONYMS.items() if k in text)
    weights = {}
    for s, weight in ((related, .42), (focus(extra), .55), (expand, .8), (core, 1)):
        for token in tokenize_bigrams(s):
            if len(token) > 1 and token not in {"如何", "案例", "方面", "我们", "哪些", "什么", "一下", "哪个", "以上", "以下", "具体"}:
                weights[token] = weight
    return weights


def overlap(text, weights):
    lower = text.lower()
    return sum(w for t, w in weights.items() if t in lower)


def phrase_score(text, parts):
    return sum(min(len(p), 8) for p in parts if len(p) > 2 and p in text)


def filters_match(row, filters):
    low, high = parse_rank_filter(filters.get("rank"))
    if filters.get("rank") and (not low or not low <= (row["rank_idx"] or 0) <= high):
        return False
    if filters.get("city") and (row["city"] or "").split("群")[0] != filters["city"]:
        return False
    if filters.get("city_tier"):
        requested = filters["city_tier"].removesuffix("城市").removesuffix("线")
        actual = (row["city_tier"] or "").removesuffix("城市").removesuffix("线")
        if not actual or not (
            actual == requested
            or ("新" not in requested + actual and (set(actual) <= set(requested) or set(requested) <= set(actual)))
        ):
            return False
    return True


@lru_cache(maxsize=2)
def catalog(path, n, last, version):
    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM cases ORDER BY id")]
        segment_ids = {r["id"]: r["case_id"] for r in conn.execute("SELECT id,case_id FROM segments")}
    df = Counter()
    for row in rows:
        row["members"] = names(row)
        source = clean_source(row["intro"] or "", "intro") + "\n" + (row["content"] or "")
        row["tokens"] = Counter(tokenize_bigrams(source.lower()))
        row["heading"] = (row["title"] or "") + " " + clean_source(row["intro"] or "", "intro")[:550]
        df.update(row["tokens"].keys())
    return rows, segment_ids, df


def snapshot():
    with get_conn() as conn:
        n, last = conn.execute("SELECT count(*),max(rowid) FROM cases").fetchone()
    from pathlib import Path
    return catalog(get_db_path(), n, last, Path(get_db_path()).stat().st_mtime_ns)


def persons(rows, name):
    if name.endswith("老师"):
        surname = name[:-2]
        candidates = {p for r in rows for p in r["members"] if p.startswith(surname)}
        direct = {p for r in rows if name in (r["content"] or "") or name in (r["intro"] or "")
                  for p in r["members"] if p in candidates}
        if len(direct or candidates) != 1:
            return [], sorted(direct or candidates)
        name = next(iter(direct or candidates))
    return [(r, name) for r in rows if name in r["members"]], []


def shortlist(rows, weighted, parts, vec, person="", text="", limit=5):
    pool = []
    for r in rows:
        score = sum(w * (1 + math.log(min(4, r["tokens"][t])) * .25)
                    for t, w in weighted.items() if r["tokens"][t])
        title = r["heading"]
        hit = phrase_score(title, parts)
        body = phrase_score(r["content"] or "", parts)
        if not person and weighted and score == 0 and hit + body == 0:
            continue
        score += overlap(title, weighted) * .45 + hit * 1.8 + body
        if len(r["members"]) > 1 and person:
            score *= .84
        if person and person in (r["content"] or ""):
            score += 2
        if "老师" in text and any(nick in (r["content"] or "") + (r["intro"] or "") for nick in re.findall(r".老师", text)):
            score += 12
        score += vec.get(r["id"], 0)
        if r["has_full_text"]:
            score += .7
        pool.append((score, r))
    pool.sort(key=lambda p: -p[0])
    picked, rest, seen = [], [], set()
    for score, row in pool:
        key = (row["intro"] or "")[:380] or row["id"]
        if key in seen:
            rest.append((score, row))
        else:
            seen.add(key)
            picked.append((score, row))
    return (picked + rest)[:limit]


def read_passages(row, query, weights, subject="", limit=3, prefer_actions=False, parts=None):
    """All excerpt offsets are relative to their own, unmodified case field."""
    cid = row["id"]
    member = subject or ("、".join(row["members"]) if len(row["members"])>1 else row["leader"]) or "未署名"
    if (row["intro"] or "").count("领导人姓名") > 1:
        member = subject or row["leader"] or "未署名"
    others = set(row["members"]) - {member}
    has_multiple = (row["intro"] or "").count("领导人姓名") > 1
    candidates = []
    parts = parts if parts is not None else focus(query).split()
    risk = re.search("风险|踩坑|误区|注意事项|避坑|教训", query)
    for field in (["intro", "content"] if row["has_full_text"] else ["intro"]):
        text = row[field] or ""
        for start, quote in passages(text, field):
            if re.match(r"(?:适用对象|标题[:：]?\s*$|目录|AM赋能案例$|ABO最佳实践案例$|(?:PF\d+)?职级|属地|城市级别|查看完整案例|方案资源预览)", quote):
                continue
            if has_multiple and (member not in quote or re.search("两位|双方|两人|他们|她们", quote)):
                continue
            if subject and len(row["members"]) > 1 and re.search("研讨会|访谈|合集|集锦", row["title"] or ""):
                # Match the speaker's own section in a shared interview.
                headers = re.findall(r"(?:^|\n)[*\s]*([\u4e00-\u9fff]{2,4})\s*(?:[:：]|\*\*)", text[:start])
                last = next((h for h in reversed(headers) if h in row["members"]), "")
                if subject not in quote and last != subject:
                    continue
                if re.search("三位|两位|他们|她们|大家共同", quote):
                    continue
            if subject and any(other in quote for other in others) and member not in quote:
                continue
            if re.search(r"\d{7,}|KPI业绩同比|[\x00-\x1f]", quote):
                continue
            if len(quote) < 12 and not any(p in quote for p in parts):
                continue
            score = overlap(quote, weights) + phrase_score(quote, parts) * 1.8
            # Preserve adjacent explanation when a short heading contains the key phrase.
            around = text[max(0, start-115):start + len(quote)+90]
            score += .19 * overlap(around, weights)
            if len(quote) >= 22:
                score += 1.5
            if re.search("案例——|^标题[:：]|^子标题[:：]|该案例非常适合|本期种花人", quote):
                score *= .2
            if re.search("通过|帮助|组织|引导|借助|实现|选择|推动|陪伴|培养|重启|邀请|跟进|打造|建议|尝试|建立|搭建|反哺", quote):
                score += 2
            if risk and re.search("违规|误区|教训|禁止|不要|未获|未拿到|违规导流|避免|踩雷|不当|失败", quote):
                score += 24
            if re.search("群.{0,6}群", query) and "群" in quote and re.search("目的|承接|负责|适合|跟进|转化|运营|分流", quote):
                score += 5
            if prefer_actions and field == "content":
                score += 4
                if re.search("邀请|邀约|领读|轮流|演练|骨干|示范|复盘|引导|提问|搭建|组织|跟进|回访|共读|调整|分享|落地|实践|设计|培养", quote):
                    score += 5
            if field == "intro":
                score += .8
            if quote.endswith(("?", "？")) or re.match(r"^\d+、.+[（(]领导人", quote):
                score *= .08
            if any(pattern in query and replacement in quote for pattern, replacement in (("大社群","大群"), ("小社群","小群"))):
                score += 9
            if subject and subject in quote:
                score += 1
            if re.search("增长|业绩|数据", query) and re.search(r"\d+(?:\.\d+)?%", quote):
                score += 3
            if re.search("挑战|痛点|难|踩坑|原因|解决", query) and re.search("难|不足|问题|误区|低|困|挑战", quote):
                score += 1
            if re.search("视觉|图标|元素|位于|图片|PPT|海报|配图|标识|颜色", quote):
                score *= .35
            if row["doc_type"] in ("ppt", "other") and field == "content" and subject and subject not in text and len(row["members"]) > 1:
                continue
            candidates.append((score, {
                "case_id": cid, "leader": member, "field": field, "offset": start,
                "evidence_quote": quote, "perspective": "原文", "has_full_text": bool(row["has_full_text"]),
            }))
    candidates.sort(key=lambda p: -p[0])
    selected = [e for _, e in candidates[:limit]]
    # On a general profile request keep a substantive body excerpt alongside the summary.
    if subject and not parts and len(selected) == limit and all(e["field"] == "intro" for e in selected):
        body = next((e for _, e in candidates if e["field"] == "content" and len(e["evidence_quote"]) >= 24), None)
        if body:
            selected[-1] = body
    return selected


def _model_search_text(plan, raw_text, people, compare, hf):
    """Prefer the diagnosis model's extracted topic/core_problems over raw wording when available."""
    if plan.get("planner") != "model+rules" or people or compare or hf.get("case_ids"):
        return ""
    raw_clean = (raw_text or "").strip()
    topic = (hf.get("topic") or "").strip() if isinstance(hf.get("topic"), str) else ""
    snippets = [topic] if topic else []
    for item in plan.get("core_problems") or []:
        if not isinstance(item, str):
            continue
        s = item.strip()
        if not s or s in snippets:
            continue
        if topic and s == raw_clean:
            continue
        snippets.append(s)
    merged = " ".join(snippets).strip()
    if not merged:
        return ""
    if constraints_text := hf.get("rank"):
        from app.rank import RANK_ABBR
        merged = merged.replace(constraints_text, " ")
        for abbreviation, name in RANK_ABBR.items():
            if name in constraints_text:
                merged = re.sub(r"(?<![a-zA-Z])" + re.escape(abbreviation) + r"(?![a-zA-Z])", " ", merged, flags=re.I)
    if city := hf.get("city"):
        merged = merged.replace(city, " ")
    return merged.strip()


async def retrieve_cases(plan, log):
    rows, seg_ids, df = snapshot()
    hf, query, intent = plan["hard_filters"], plan["query"], plan["intent"]
    people = hf.get("people") or ([hf["person_name"]] if hf.get("person_name") else [])
    compare = not people and intent == "compare"
    text = query
    if constraints_text := hf.get("rank"):
        from app.rank import RANK_ABBR
        text = text.replace(constraints_text, " ")
        for abbreviation, name in RANK_ABBR.items():
            if name in constraints_text:
                text = re.sub(r"(?<![a-zA-Z])" + re.escape(abbreviation) + r"(?![a-zA-Z])", " ", text, flags=re.I)
    for p in people + [hf.get("city", "")]:
        if p:
            text = text.replace(p, " ")
    if hf.get("case_ids"):
        rows = [r for r in rows if r["id"] in hf["case_ids"]]
    named_titles = re.findall(r"《([^《》]{2,})》", query)
    if named_titles and not people:
        rows = [r for r in rows if any(title in (r["title"] or "") for title in named_titles)]
    constraints = {k: hf[k] for k in ("rank", "city", "city_tier") if hf.get(k)}
    scope = [r for r in rows if filters_match(r, constraints)]
    terms = [x for x in plan.get("terms", []) if x["meaning"] not in (hf.get("rank") or "")]
    model_text = _model_search_text(plan, query, people, compare, hf)
    model_weights = query_terms(model_text, terms) if model_text else {}
    if model_weights and any(df[k] for k in model_weights):
        search_text = model_text
        parts = focus(model_text).split()
        weights = model_weights
    else:
        search_text = text
        parts = focus(text).split()
        weights = query_terms(text, terms, " ".join(plan.get("core_problems", [])) if not people else "")
    if constraints:
        for token in tokenize_bigrams((hf.get("rank") or "") + " " + (hf.get("city_tier") or "")):
            weights.pop(token, None)
    if hf.get("case_ids"):
        weights = {}
    weighted = {t: w * math.log(1 + (len(rows)+1) / (1 + df[t])) for t, w in weights.items()}
    for token in re.findall(r"[一二三四五六七八九十]+[张个类项步种]\w|\d+后|\d+分|重启|踩坑|创办人家族", text):
        if any(token in (r["intro"] or "") + (r["content"] or "") for r in scope):
            weighted[token] = 24
    vec, degraded = {}, False
    if not people and not hf.get("case_ids") and weights and not compare and scope:
        allowed_seg_ids = None
        if constraints:
            scope_case_ids = {r["id"] for r in scope}
            allowed_seg_ids = {sid for sid, cid in seg_ids.items() if cid in scope_case_ids}
        if allowed_seg_ids is None or allowed_seg_ids:
            index = await load_hybrid_index()
            try:
                for pos, sid in enumerate(await index.dense.search(search_text, k=15, allowed_ids=allowed_seg_ids)):
                    vec.setdefault(seg_ids.get(sid), 4 / (1 + .25 * pos))
            except Exception:
                degraded = True

    topics = []
    if not people and not compare and not hf.get("case_ids"):
        from app.knowledge import TOPICS
        topics = [key for key, regex in TOPICS.items() if re.search(regex, query, re.I)][:3]
        if topics:
            with get_conn() as conn:
                if conn.execute("SELECT 1 FROM sqlite_master WHERE name='evidence_topics'").fetchone():
                    for cid, hits in conn.execute(
                        f"SELECT case_id,count(distinct topic) FROM evidence_topics WHERE topic IN ({','.join('?' * len(topics))}) GROUP BY case_id", topics):
                        vec[cid] = vec.get(cid, 0) + 2 * hits
    ranked, missing, ambiguous, requested_groups = [], [], [], []
    if people:
        for p in people[:3]:
            matched, options = persons(scope, p)
            if not matched:
                missing.append(p)
                ambiguous.extend(options)
            name = matched[0][1] if matched else p
            side = shortlist([r for r, _ in matched], weighted, parts, vec, name, query, 3 if len(people)>1 else 5)
            ranked.append([(s, r, name, p) for s, r in side])
    elif compare:
        for phrase in hf.get("compare", [])[:2]:
            w = query_terms(phrase)
            side = shortlist(scope, w, focus(phrase).split(), vec, limit=3) if w else []
            ranked.append([(s, r, "", phrase) for s, r in side])
    elif (weights and any(df[k] for k in weights)) or hf.get("case_ids") or constraints:
        ranked = [[(s, r, "", "") for s, r in shortlist(scope, weighted, parts, vec)]]
        facets = list(dict.fromkeys(re.findall(r"(?:^|[、，,和与及])([一-龥]{2,6}?群)(?=[、，,和与及]|分别|各自|$)", query)))
        if len(facets) >= 2:
            # Require actionable evidence within each named group. A title or tag is insufficient.
            requested_groups = facets[:5]
            ranked = []
            used = set()
            for facet in requested_groups:
                options = []
                for r in scope:
                    source = (r["content"] or "") + "\n" + clean_source(r["intro"] or "", "intro")
                    if facet not in source:
                        continue
                    for _, quote in passages(source, "content"):
                        if facet not in quote or len(quote) < 20 or quote.endswith(("？", "?")):
                            continue
                        score = min(90, len(quote)) / 40 + sum(
                            2 for word in ("目标","邀请","引流","分流","内容","服务","设计","承接","跟进","方式","培养","课程","提供","运营")
                            if word in quote)
                        options.append((score, r))
                if options:
                    score, row = max(options, key=lambda p:(p[1]["id"] not in used, p[0]))
                    ranked.append([(score, row, "", facet)])
                    used.add(row["id"])
    picked, seen = [], set()
    for i in range(5):
        for side in ranked:
            if i < len(side):
                item = side[i]
                if requested_groups or item[1]["id"] not in seen:
                    picked.append(item)
                    seen.add(item[1]["id"])
    picked = picked[:5]
    log.append({"tool": "lookup_leader_cases" if people else "search_cases",
                "params": {"query": search_text, "topics": topics, "people": people, "filters": constraints, "top_k": 5,
                           "terms": list(weights), "case_ids": hf.get("case_ids", [])},
                "result": [{"case_id": r["id"], "score": round(s, 2), "subject": subject,
                            "side": side} for s,r,subject,side in picked],
                "degraded_bm25": degraded, "missing": missing, "ambiguous": ambiguous})
    meta, evidence, details = [], [], []
    # Detail lookup is batched and scoped to the IDs which survived ranking.
    ids = [row["id"] for _,row,_,_ in picked if row["has_full_text"]]
    bodies = {}
    if ids:
        with get_conn() as conn:
            bodies = {r["id"]:r["content"] for r in conn.execute(
                f"SELECT id,content FROM cases WHERE id IN ({','.join('?' * len(ids))}) AND has_full_text=1", ids)}
    for score, row, subject, side in picked:
        row = dict(row, content=bodies.get(row["id"], ""))
        fields = ("title", "leader", "city", "city_tier", "rank_idx", "rank_current", "has_full_text", "doc_type")
        item = {k: row[k] for k in fields}
        item.update(case_id=row["id"], leader=subject or row["leader"], members=row["members"])
        if not any(c["case_id"] == row["id"] for c in meta):
            meta.append(item)
        if row["has_full_text"] and row["id"] not in details:
            details.append(row["id"])
        span_weights = {**weighted, side: 35} if side and not subject else weighted
        span_limit = 6 if hf.get("case_ids") else 4 if people else 3 if (compare or requested_groups) else 2
        spans = read_passages(row, text, span_weights, subject,
                              limit=span_limit,
                              prefer_actions=bool(hf.get("case_ids")),
                              parts=parts)
        if requested_groups:
            spans = [e for e in spans if side in e["evidence_quote"] and len(e["evidence_quote"]) >= 20]
        for e in spans:
            e["side"] = side
        evidence.extend(spans)
    if details:
        log.append({"tool": "get_case_detail", "params": {"case_ids": details},
                    "result": [{"case_id": e["case_id"], "field": e["field"], "offset": e["offset"]}
                               for e in evidence if e["field"] == "content"]})
    note = ""
    if constraints:
        desc = "、".join(constraints.values())
        note = f"已按「{desc}」严格筛选（只采信档案中明确标注的职级与城市，未擅自放宽条件）。"
    event = re.search(r"工作坊|研讨会|分享会", query)
    if people and event and not any(
            event[0] in ((r["title"] or "") + (r["intro"] or "")) for _,r,_,_ in picked):
        note += "暂未在库里核实到指定场次，下面先按人物帮你梳理相关档案。"
    if requested_groups:
        uncovered = [group for group in requested_groups if not any(e["side"] == group for e in evidence)]
        if uncovered:
            note += "库里暂时没有找到足以说明「" + "、".join(uncovered) + "」具体做法的独立片段。"
    if missing:
        note += "库里目前未能唯一确认「" + "、".join(missing) + "」的档案，方便的话可以补充完整姓名或所在城市。"
        if ambiguous:
            note += "同姓的领导人有：" + "、".join(ambiguous[:5]) + "，你指的可能是哪一位？"
    return meta, evidence, note, degraded

