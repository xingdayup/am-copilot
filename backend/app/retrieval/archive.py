"""Shortlist independent archives, then read only matching evidence spans from SQLite."""
import math
import re
from collections import Counter
from functools import lru_cache

from app.config import get_settings
from app.database import get_conn, get_db_path
from app.knowledge import clean_source, names, passages
from app.llm_client import rerank_documents
from app.normalize import tokenize_bigrams
from app.rank import RANK_ORDER, parse_rank_filter
from app.retrieval.index import load_dense_index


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


_STRICT_ONLY_RE = re.compile(r"只看(?!不)|只要|仅看|仅限|只查|只找|必须(?:是|为|满足)|严格(?:按|筛选|限定)")
_DEDUP_STRIP_RE = re.compile(r"[\s《》【】\[\]()（）\-－—·•*#:：、,，.。;；!！?？\"'“”‘’]+")


def _norm_dedup(text: str) -> str:
    return _DEDUP_STRIP_RE.sub("", (text or "").lower())


def _is_near_duplicate(text_a: str, text_b: str) -> bool:
    a, b = _norm_dedup(text_a), _norm_dedup(text_b)
    if not a or not b:
        return False
    if a == b:
        return True
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if len(shorter) >= 14 and shorter in longer:
        return True
    bg_a = {a[i:i + 2] for i in range(len(a) - 1)}
    bg_b = {b[i:i + 2] for i in range(len(b) - 1)}
    if not bg_a or not bg_b:
        return False
    jaccard = len(bg_a & bg_b) / len(bg_a | bg_b)
    return jaccard >= 0.65


def _case_title_key(row) -> tuple:
    leader = (row.get("leader") or "").strip()
    title = _norm_dedup(row.get("title") or "").removesuffix("案例")
    if leader and len(title) >= 4:
        return (leader, title)
    return ()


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
    picked, rest, seen_intro, seen_title = [], [], set(), set()
    for score, row in pool:
        intro_key = (row["intro"] or "")[:380] or row["id"]
        title_key = _case_title_key(row)
        if title_key and title_key in seen_title:
            # Exact same leader + normalized title is a duplicate archive copy; never pad it back.
            continue
        if intro_key in seen_intro:
            rest.append((score, row))
        else:
            seen_intro.add(intro_key)
            if title_key:
                seen_title.add(title_key)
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
    selected = []
    for _, cand in candidates:
        if any(_is_near_duplicate(cand["evidence_quote"], prev["evidence_quote"]) for prev in selected):
            continue
        selected.append(cand)
        if len(selected) >= limit:
            break
    # On a general profile request keep a substantive body excerpt alongside the summary.
    if subject and not parts and len(selected) == limit and all(e["field"] == "intro" for e in selected):
        body = next(
            (e for _, e in candidates
             if e["field"] == "content" and len(e["evidence_quote"]) >= 24
             and not any(_is_near_duplicate(e["evidence_quote"], prev["evidence_quote"]) for prev in selected[:-1])),
            None,
        )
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


async def _dense_scores(search_text, scope, seg_ids, has_constraints):
    vec, degraded = {}, False
    if not scope:
        return vec, degraded
    allowed_seg_ids = None
    if has_constraints:
        scope_case_ids = {r["id"] for r in scope}
        allowed_seg_ids = {sid for sid, cid in seg_ids.items() if cid in scope_case_ids}
    if allowed_seg_ids is None or allowed_seg_ids:
        dense = await load_dense_index()
        try:
            for pos, sid in enumerate(await dense.search(search_text, k=15, allowed_ids=allowed_seg_ids)):
                vec.setdefault(seg_ids.get(sid), 4 / (1 + .25 * pos))
        except Exception:
            degraded = True
    return vec, degraded


async def _rerank_candidates(query, candidates, weighted, parts, terms, constraints, relaxed_info):
    """Cross-encoder reranking over Top-10 candidates via dedicated /rerank model (e.g. Qwen3-Reranker)."""
    if not get_settings().rerank_gateway.enabled or len(candidates) <= 2:
        return candidates[:5], False, []

    rerank_query = query
    if terms:
        gloss = "；".join(f"{t['term']}={t['meaning']}" for t in terms[:4] if t.get("term") and t.get("meaning"))
        if gloss:
            rerank_query = f"{query}（术语参考：{gloss}）"

    docs = []
    for _, row, subject, _ in candidates:
        preview_spans = read_passages(row, query, weighted, subject, limit=1, parts=parts)
        snippet = preview_spans[0]["evidence_quote"][:180] if preview_spans else (row["intro"] or "")[:180]
        rank_idx = row.get("rank_idx") or 0
        rank_label = (
            f"{row['rank_current']}(第{rank_idx}/{len(RANK_ORDER)}级)"
            if row.get("rank_current") and rank_idx > 0
            else (row.get("rank_current") or "")
        )
        loc = "·".join(s for s in (row.get("city"), row.get("city_tier")) if s)
        profile = " | ".join(s for s in (subject or row.get("leader"), loc, rank_label) if s)
        docs.append(f"《{(row.get('title') or '')[:60]}》{('（' + profile + '）') if profile else ''}：{snippet}")

    try:
        scored = await rerank_documents(rerank_query, docs, top_n=len(docs))
        if not scored:
            return candidates[:5], False, []
        top_score = scored[0][1]
        kept_indices = []
        for idx, rel in scored:
            # When strong topic hits exist (top_score >= 0.4), drop clearly off-topic tangents (< 0.05)
            if top_score >= 0.4 and rel < 0.05 and len(kept_indices) >= 2:
                continue
            kept_indices.append(idx)
            if len(kept_indices) >= 5:
                break
        if not kept_indices:
            return candidates[:5], False, []
        kept_set = set(kept_indices)
        reordered = [candidates[i] for i in kept_indices]
        dropped = [candidates[i][1]["id"] for i in range(len(candidates)) if i not in kept_set]
        return reordered, True, dropped
    except Exception:
        return candidates[:5], False, []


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
    all_terms = plan.get("terms") or []
    terms = [x for x in all_terms if x["meaning"] not in (hf.get("rank") or "")]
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
        if any(token in (r["intro"] or "") + (r["content"] or "") for r in (scope or rows)):
            weighted[token] = 24
    vec, degraded = {}, False
    if not people and not hf.get("case_ids") and weights and not compare and scope:
        vec, degraded = await _dense_scores(search_text, scope, seg_ids, bool(constraints))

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

    has_topic_signal = bool(weights and any(df[k] for k in weights))
    can_rerank = (
        get_settings().rerank_gateway.enabled
        and not people
        and not compare
        and not hf.get("case_ids")
        and has_topic_signal
    )
    shortlist_k = 10 if can_rerank else 5

    ranked, missing, ambiguous, requested_groups = [], [], [], []
    relaxed_info = None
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
    elif has_topic_signal or hf.get("case_ids") or constraints:
        strict_side = shortlist(scope, weighted, parts, vec, limit=shortlist_k)
        # Strict-first + transparent soft relaxation:
        # Only when strict matches == 0 AND the user asked a substantive business question
        # AND did not explicitly demand strict-only filtering.
        if (
            not strict_side
            and constraints
            and has_topic_signal
            and not hf.get("case_ids")
            and not named_titles
            and not _STRICT_ONLY_RE.search(query)
        ):
            steps = []
            if "rank" in constraints and any(k in constraints for k in ("city", "city_tier")):
                steps.append({"rank": constraints["rank"]})
                steps.append({k: v for k, v in constraints.items() if k != "rank"})
            steps.append({})
            for kept in steps:
                cand_scope = rows if not kept else [r for r in rows if filters_match(r, kept)]
                if not cand_scope:
                    continue
                cand_vec = dict(vec)
                if not scope:
                    dense_v, dense_deg = await _dense_scores(search_text, cand_scope, seg_ids, bool(kept))
                    for cid, sc in dense_v.items():
                        cand_vec[cid] = cand_vec.get(cid, 0) + sc
                    degraded = degraded or dense_deg
                relaxed_side = shortlist(cand_scope, weighted, parts, cand_vec, limit=shortlist_k)
                if relaxed_side:
                    strict_side = relaxed_side
                    dropped_vals = [v for k, v in constraints.items() if k not in kept]
                    relaxed_info = {
                        "from": dict(constraints),
                        "kept": dict(kept),
                        "dropped": dropped_vals,
                    }
                    break

        ranked = [[(s, r, "", "") for s, r in strict_side]]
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
    max_pick = shortlist_k if (can_rerank and not requested_groups) else 5
    for i in range(max_pick):
        for side in ranked:
            if i < len(side):
                item = side[i]
                if requested_groups or item[1]["id"] not in seen:
                    picked.append(item)
                    seen.add(item[1]["id"])
    picked = picked[:max_pick]

    reranked, rerank_dropped = False, []
    if can_rerank and not requested_groups and len(picked) > 2:
        picked, reranked, rerank_dropped = await _rerank_candidates(
            query, picked, weighted, parts, all_terms, constraints, relaxed_info,
        )
    else:
        picked = picked[:5]

    tool_entry = {
        "tool": "lookup_leader_cases" if people else "search_cases",
        "params": {"query": search_text, "topics": topics, "people": people, "filters": constraints, "top_k": 5,
                   "terms": list(weights), "case_ids": hf.get("case_ids", [])},
        "result": [{"case_id": r["id"], "score": round(s, 2), "subject": subject,
                    "side": side} for s, r, subject, side in picked],
        "degraded_bm25": degraded, "missing": missing, "ambiguous": ambiguous,
    }
    if relaxed_info:
        tool_entry["filter_relaxed"] = relaxed_info
    if reranked:
        tool_entry["reranked"] = True
        tool_entry["rerank_dropped"] = rerank_dropped
    log.append(tool_entry)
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
        item.update(
            case_id=row["id"],
            leader=subject or row["leader"],
            members=row["members"],
            filter_relaxed=bool(relaxed_info),
        )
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
        if relaxed_info:
            dropped_desc = "、".join(relaxed_info["dropped"])
            kept_desc = "、".join(relaxed_info["kept"].values())
            if kept_desc:
                note = (
                    f"库里暂未收录同时标注「{desc}」且直接涉及该主题的案例，"
                    f"已保留「{kept_desc}」并放宽「{dropped_desc}」，为你补充以下可迁移参考（各案例真实城市与职级已标明）。"
                )
            else:
                note = (
                    f"库里暂未收录同时标注「{desc}」且直接涉及该主题的案例，"
                    f"已保留核心业务问题并放宽「{dropped_desc}」条件，为你补充以下可迁移参考（各案例真实城市与职级已标明）。"
                )
        else:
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
        if ambiguous:
            note += (
                "库里目前未能唯一确认「" + "、".join(missing) + "」的档案，请补充完整姓名或所在城市。"
                "同姓的领导人有：" + "、".join(ambiguous[:5]) + "，你指的可能是哪一位？"
            )
        else:
            note += (
                "库里目前暂未收录「" + "、".join(missing) + "」的档案，请核对姓名或补充所在城市；"
                "如果想了解相关主题的通用做法，也可以直接按主题提问。"
            )
    return meta, evidence, note, degraded

