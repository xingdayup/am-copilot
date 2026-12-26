"""Generate a selection plan. Only the renderer can print facts, quotes and source identities."""
import json
import re

from app.clarify import build_clarify_card, render_clarify_markdown
from app.coaching import RISKS, actionable, discussion, guide_for, prioritized, transfers
from app.config import get_settings
from app.evidence_brief import grounded_brief
from app.llm_client import chat_completion, chat_completion_stream
from app.normalize import tokenize_bigrams
from app.prompts import CHAT_PROMPT, PLAN_PROMPT, build_conversational_prompt, load_prompt_section


def _tip(text, leaders):
    if not isinstance(text, str) or not 6 <= len(text) <= 130:
        return ""
    if any(name and name in text for name in leaders):
        return ""
    if re.search(r'[\d“”"\[\]【】%#\n<>]|CASE|https?|导致|证明|实现了|提升了|因此|普遍|都曾|案例中|原文|数据显示|显著', text, re.I):
        return ""
    return text if re.match("建议|可请|可由|可以|可引导|可先|可与|可让|可借鉴", text) else "建议 AM " + text


_GROUND_STOP = frozenset({
    "建议", "可以", "可请", "可由", "可引导", "可先", "可与", "可让", "可借鉴",
    "引导", "追问", "对照", "确认", "结合", "围绕", "针对", "优先", "进一步",
    "继续", "明确", "梳理", "复盘", "设计", "安排", "考虑", "避免", "关注", "了解",
    "帮助", "协助", "带动", "推动", "落实", "加强", "提升", "改进", "优化",
    "一个", "一些", "这个", "那个", "我们", "以及", "需要", "如何", "什么",
    "时候", "业务", "情况", "做法", "方面", "相关", "能够", "不是", "已经",
    "就是", "是否", "自己", "这样", "这些", "可能", "为了", "通过", "不同",
    "各自", "分别", "每个", "对于", "关于", "同时", "并且", "然后", "如果",
    "或者", "一起", "进行",
})


def _content_bigrams(text):
    return {t for t in tokenize_bigrams(str(text)) if len(t) > 1 and t not in _GROUND_STOP
            and not re.fullmatch(r"[a-z0-9]+", t)}


def _grounded_tip(text, quotes):
    """Keep a suggestion only when enough of its content wording appears in one supporting quote."""
    terms = _content_bigrams(text)
    if not terms or not quotes:
        return False
    return any(len(terms & _content_bigrams(quote)) / len(terms) >= 0.2 for quote in quotes)


def _quote_refs(value, count):
    if type(value) is int:
        value = [value]
    if isinstance(value, list) and value and all(type(i) is int and 0 <= i < count for i in value):
        return value
    return None


def _validated_tip(item, evidence, leaders, single_ref=False):
    """Return (text, evidence indexes); missing or unsupported references drop the tip."""
    all_quotes = [e["evidence_quote"] for e in evidence]
    if isinstance(item, dict):
        text = _tip(item.get("text"), leaders)
        refs = _quote_refs(item.get("evidence"), len(evidence))
        if not text or not refs or (single_ref and len(refs) != 1):
            return "", []
        return (text, refs) if _grounded_tip(text, [evidence[i]["evidence_quote"] for i in refs]) else ("", [])
    text = _tip(item, leaders)  # 兼容旧格式；仍须有证据字面支撑
    return (text, []) if text and _grounded_tip(text, all_quotes) else ("", [])


def _ref(e):
    return f"[{e['case_id']} | {e['leader']} | 原文]"


def _select(evidence, indices, intent, target):
    # At most two spans from a single case. Comparisons need at least one per side.
    ordered = [evidence[i] for i in indices]
    pool = ordered + [e for e in evidence if e not in ordered]
    out, used = [], set()
    keys = ["side", "case_id"] if intent == "compare" else ["case_id"]
    for key in keys:
        seen = set()
        for e in pool:
            label = e[key]
            if not label or label in seen or e["evidence_quote"] in used or len(out) >= target:
                continue
            if key == "case_id" and any(row[key] == label for row in out):
                continue
            out.append(e)
            seen.add(label)
            used.add(e["evidence_quote"])
    if intent == "compare":
        # Preserve both sides even when a long answer focuses on just one person.
        out = []
        for n in range(2):
            for side in dict.fromkeys(e["side"] for e in pool):
                group = [e for e in pool if e["side"] == side and
                         all(e["evidence_quote"] != s["evidence_quote"] for s in out)]
                if group and len(out) < target:
                    out.append(group[0])
        return out
    if len(out) < target:
        for e in pool:
            if e["evidence_quote"] not in used and len(out) < target and sum(s["case_id"] == e["case_id"] for s in out) < 2:
                out.append(e)
                used.add(e["evidence_quote"])
    return out


def _materials(items, boundary, audit):
    lines = ["## 内部物料与附件"]
    audit["material_ids"] = []
    for i, item in enumerate(items[:3], 1):
        audit["material_ids"].append(item["id"])
        lines.append(f"{i}. **{item['material_title']}** [CMS {item['article_id']}]")
        if item["snippet"]:
            lines.append("原文依据：" + item["snippet"])
        for extra in item.get("extra_quotes", []):
            lines.append("原文依据：" + extra)
        names = [a["name"] for a in item["attachments"] if a.get("name") and not re.search(r"[\r\n]", a["name"])]
        if item["requested_format"] and not item["format_match"]:
            lines.append("未核实所需文件格式，仅作同主题参考。")
        elif names and (not audit.get("gap") or item["requested_format"]):
            lines.append("附件预览　" + "、".join(names[:2]))
        elif item["attachment_count"]:
            lines.append(f"可在右侧查看附件，原库共收录 {item['attachment_count']} 项。")
    return lines + ["## 使用与时效边界", boundary]


def _safe_plan_text(text, leaders, *, allow_quotes=False, min_len=6, max_len=160):
    if not isinstance(text, str):
        return ""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not min_len <= len(cleaned) <= max_len:
        return ""
    if any(name and name in cleaned for name in leaders):
        return ""
    bad = (
        r'[\[\]【】%％#\n<>]|CASE|https?|\d+\s*(?:[%％万千百亿倍元人名家])|'
        r'导致|证明|实现了|提升了|数据显示|显著|案例中|原文'
    )
    if re.search(bad, cleaned, re.I):
        return ""
    return cleaned


def _model_discussion(plan, leaders, guide, query, request=""):
    """Use tailored model steps/opening/review when safe and present; otherwise fall back to local guides."""
    if re.search("话术|怎么说|怎么问|如何开场|模拟对话|怎么复盘|如何复盘|复盘清单|复盘表|复盘提纲", request):
        return None
    raw_steps = plan.get("steps")
    if not isinstance(raw_steps, list):
        return None
    steps = []
    for item in raw_steps[:4]:
        if not isinstance(item, dict):
            continue
        title = _safe_plan_text(item.get("title"), leaders, min_len=2, max_len=16)
        detail = _safe_plan_text(item.get("detail"), leaders, min_len=10, max_len=140)
        if title and detail:
            steps.append((title, detail))
    if len(steps) < 2:
        return None
    opening = _safe_plan_text(plan.get("opening"), leaders, allow_quotes=True, min_len=8, max_len=140)
    review = _safe_plan_text(plan.get("review"), leaders, min_len=8, max_len=140)
    out = ["## 辅导步骤"]
    for i, (title, detail) in enumerate(steps, 1):
        out.append(f"{i}. **{title}**　{detail}")
    out.extend([
        "## 可以这样问 ABO",
        opening or guide.opening,
        "## 下次怎么复盘",
        review or guide.review,
    ])
    return out


_OFFLINE_CHAT_INTRO = (
    "你好！我是 **AM Copilot**，你的安利属地备课与辅导伙伴。\n\n"
    "平时备课或辅导 ABO 前，你可以直接找我聊这几件事：\n"
    "- **查一线实战案例**：按业务卡点、主题、城市或职级筛选真实领导人做法，每处事实都能点开核对原档；\n"
    "- **找物料与活动方案**：快速检索内部 PPT、海报、产品介绍和往期活动方案；\n"
    "- **一起理辅导思路**：结合真实案例帮你打磨沟通切入点、辅导动作和复盘问题。\n\n"
    "你想先从哪块聊起？比如直接问我“三线城市 EM 以下怎么用读书会吸引新朋友？”或者“帮我找读书会案例和配套 PPT”都可以。"
)

_CITE_ID_RE = re.compile(
    r"(?:[\[【]\s*(CASE[A-Z0-9]+)\s*(?:[|｜]\s*[^\]】]+?)?\s*[\]】])|\b(CASE\d{4,}|CASE[A-F0-9]{8})\b",
    re.I,
)
_PARTIAL_CITE_TAIL_RE = re.compile(r"(?:[\[【][^\[\]【】]{0,48}|CASE[A-Z0-9]{0,12})$", re.I)


def _sanitize_case_citations(text: str, allowed_ids: set) -> str:
    """Keep verified [CASE_ID] citations intact and quietly strip any ungrounded/hallucinated IDs."""
    if not text:
        return ""

    def _replace(match):
        cid = (match.group(1) or match.group(2) or "").strip().upper()
        if cid in allowed_ids:
            return match.group(0)
        return ""

    return _CITE_ID_RE.sub(_replace, text)


def _extract_cited_ids(text: str, allowed_ids: set) -> list:
    found = []
    for match in _CITE_ID_RE.finditer(text or ""):
        cid = (match.group(1) or match.group(2) or "").strip().upper()
        if cid in allowed_ids and cid not in found:
            found.append(cid)
    return found


def _build_conversational_messages(
    diagnosis: dict,
    experiences: list,
    materials: list,
    meta: dict,
    user_message: str,
    history: list | None,
    filter_note: str,
    boundary_notice: str,
    wiki_refs: list | None,
) -> list:
    intent = diagnosis.get("intent") or "advise"
    query = user_message or diagnosis.get("query") or ""
    messages = [{"role": "system", "content": build_conversational_prompt(intent)}]

    # Carry concise recent conversation turns for natural multi-turn flow
    for turn in (history or [])[-2:]:
        if not isinstance(turn, dict):
            continue
        u_msg = str(turn.get("message") or "").strip()
        a_msg = str(turn.get("answer") or "").strip()
        if u_msg:
            messages.append({"role": "user", "content": u_msg[:300]})
        if a_msg:
            messages.append({"role": "assistant", "content": a_msg[:420]})

    # Build clean context block for the current question
    sections = [f"当前提问：{query}"]
    if diagnosis.get("query") and diagnosis["query"].strip() != query.strip():
        sections.append(f"结合上下文理解后的完整问题：{diagnosis['query']}")
    if filter_note:
        sections.append(f"本次硬条件筛选说明：{filter_note}")

    if experiences:
        ev_lines = []
        for idx, e in enumerate(experiences[:10], 1):
            m = meta.get(e["case_id"], {})
            kind = "仅简介" if not e.get("has_full_text") else ("简介" if e.get("field") == "intro" else "正文")
            profile = " · ".join(
                s for s in [e.get("side"), m.get("city"), m.get("city_tier"), m.get("rank_current")] if s
            )
            head = f"{idx}. [{e['case_id']}] {e.get('leader') or '未署名'}（{kind}"
            if profile:
                head += f" · {profile}"
            head += f"）《{m.get('title') or e['case_id']}》"
            ev_lines.append(f"{head}\n   原档摘录：{e['evidence_quote']}")
        sections.append("【原档证据（事实与引用必须严格基于此，不可编造新编号）】\n" + "\n".join(ev_lines))

    if materials:
        mat_lines = []
        for idx, item in enumerate(materials[:4], 1):
            atts = [a.get("name") for a in item.get("attachments") or [] if a.get("name")][:3]
            line = f"{idx}. [CMS {item['article_id']}] 《{item['material_title']}》"
            if item.get("snippet"):
                line += f"\n   摘录：{item['snippet']}"
            if atts:
                line += f"\n   附件线索：{'、'.join(atts)}"
            if item.get("requested_format") and not item.get("format_match"):
                line += "\n   备注：暂未核实所需文件格式，仅作同主题参考"
            mat_lines.append(line)
        sections.append("【内部物料线索（CMS）】\n" + "\n".join(mat_lines))

    if wiki_refs and intent in ("advise", "topic"):
        wiki_lines = []
        for w in wiki_refs[:2]:
            digest = (w.get("prompt_digest") or "").strip()
            if digest:
                wiki_lines.append(f"- 《{w.get('title', '')}》：{w.get('summary', '')}\n{digest}")
        if wiki_lines:
            sections.append(
                "【方法论百科参考（仅用于拓展全局辅导框架，不可把其中未出现在上方原档证据里的编号当成本次引用）】\n"
                + "\n\n".join(wiki_lines)
            )

    if boundary_notice:
        sections.append(f"【使用与时效提醒】\n{boundary_notice}")

    messages.append({"role": "user", "content": "\n\n".join(sections)})
    return messages


def _finalize_conversational_audit(
    full_text: str,
    intent: str,
    experiences: list,
    materials: list,
    wiki_refs: list | None,
    audit: dict,
) -> None:
    allowed_ids = {e["case_id"].upper() for e in experiences}
    cited_ids = _extract_cited_ids(full_text, allowed_ids)
    selected_spans = [
        {k: e[k] for k in ("case_id", "field", "offset", "leader")}
        for e in experiences
        if e["case_id"].upper() in cited_ids
    ]
    if not selected_spans and experiences and intent != "material":
        selected_spans = [{k: e[k] for k in ("case_id", "field", "offset", "leader")} for e in experiences[:4]]
    audit["mode"] = "model_conversational"
    audit["selected"] = selected_spans
    if materials:
        audit["material_ids"] = [m["id"] for m in materials[:3]]
    if wiki_refs:
        audit["wiki_ids"] = [w["id"] for w in wiki_refs[:2] if w.get("id")]
    if intent in ("advise", "topic") and (experiences or wiki_refs):
        audit["coaching"] = "conversational"


def _human_no_match_reply(filter_note: str, boundary_notice: str) -> str:
    extra = f"\n\n{boundary_notice}" if boundary_notice else ""
    if filter_note:
        return (
            f"{filter_note}目前在这个条件下暂未找到完全匹配的直接案例。\n\n"
            "如果你想先找思路，可以告诉我把职级或城市范围稍微放宽一点，或者换一个更具体的业务主题，我马上再帮你筛一遍。"
            + extra
        )
    return (
        "我在现有资料库里找了一圈，暂未找到直接相关的案例或物料。\n\n"
        "你可以试试补充领导人全名、换个更口语的说法，或者直接告诉我你明天要解决的具体场景，我们一起换个方向找找看。"
        + extra
    )


async def _render_chat_reply(query: str, audit: dict) -> str:
    if get_settings().online:
        try:
            reply = await chat_completion(
                [{"role": "system", "content": CHAT_PROMPT}, {"role": "user", "content": query}],
                json_mode=False,
                temperature=0.4,
            )
            text = (reply or "").strip()
            if text:
                audit["mode"] = "model_chat"
                return text
        except Exception as exc:
            audit["reason"] = type(exc).__name__
    return _OFFLINE_CHAT_INTRO


def _render_person_shortcut(query: str, experiences: list, meta: dict, audit: dict):
    if re.search("所属城市|哪个城市|哪里人|所在城市|哪个群|属地在哪", query):
        match = next(
            (e for e in experiences if meta[e["case_id"]]["city"] and "群" not in meta[e["case_id"]]["city"]),
            None,
        ) or next((e for e in experiences if meta[e["case_id"]]["city"]), None)
        if match:
            city = meta[match["case_id"]]["city"]
            audit["selected"] = [dict(case_id=match["case_id"], field="city", value=city)]
            return f"> 核心结论：档案标注的属地为{city}。\n\n出处：{_ref(match)}"
        return "> 核心结论：该人物档案未明确标注属地，无法据此确认所在城市。"
    if re.search(r"图(?:有吗|片|在哪里|在哪|可否|能否|下载)|有.*图[吗么？?]", query):
        audit["selected"] = [{"case_id": e["case_id"], "field": "title"} for e in experiences[:1]]
        return (
            "> 核心结论：目前检索到的是文字档案，无法从中确认有可用的原图或下载链接。\n\n"
            "## 相关档案\n" + _ref(experiences[0]) + " " + meta[experiences[0]["case_id"]]["title"] +
            "\n\n可继续按主题检索文字做法，或提供原图的完整物料名称。"
        )
    return None


async def _request_model_plan(query: str, intent: str, primary: list, audit: dict, wiki_refs=None) -> dict:
    inputs = (
        [
            dict(i=i, name=m["material_title"], quotes=[q["text"] for q in m["quotes"]],
                 files=[a["name"] for a in m["attachments"][:3]])
            for i, m in enumerate(primary)
        ]
        if intent == "material"
        else [
            dict(i=i, source=e["case_id"], person=e["leader"], side=e["side"],
                 field=e["field"], text=e["evidence_quote"])
            for i, e in enumerate(primary)
        ]
    )
    if not (get_settings().online and inputs):
        audit.update(mode="extractive", reason="offline" if primary else "no_cases")
        return {}
    try:
        scene_prompt = load_prompt_section(intent)
        audit["prompt_section"] = intent
        user_payload = {"question": query, "intent": intent, "evidence": inputs}
        if intent in ("advise", "topic") and wiki_refs:
            notes = [
                {"title": w.get("title", ""), "summary": w.get("summary", ""), "digest": w.get("prompt_digest", "")}
                for w in wiki_refs[:2]
                if w.get("prompt_digest")
            ]
            if notes:
                user_payload["methodology_notes"] = notes
                audit["wiki_ids"] = [w["id"] for w in wiki_refs[:2] if w.get("id")]
        raw = await chat_completion(
            [
                {"role": "system", "content": scene_prompt},
                {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)},
            ],
            json_mode=True,
            temperature=0,
        )
        plan = json.loads(raw)
        if not isinstance(plan, dict) or not isinstance(plan.get("selected"), list):
            raise ValueError("invalid selection")
        audit["mode"] = "model_selection"
        return plan
    except Exception as exc:
        audit.update(mode="extractive", reason=type(exc).__name__)
        return {}


def _render_material_answer(query: str, materials: list, plan: dict, indices: list, gap: bool, boundary_notice: str, audit: dict) -> str:
    quote_indices = plan.get("quote_indices", {})
    selected = []
    for i in (indices or list(range(min(len(materials), 3)))):
        item = dict(materials[i])
        j = quote_indices.get(str(i)) if isinstance(quote_indices, dict) else None
        if type(j) is int and 0 <= j < len(item["quotes"]):
            item["snippet"] = item["quotes"][j]["text"]
        if re.search("游戏|互动|系列|主题|玩法|活动参考", query):
            item["extra_quotes"] = [
                q["text"] for q in item["quotes"]
                if q["text"] != item["snippet"] and re.search("游戏|互动|玩法|活动主题|系列", q["text"])
            ][:1]
        selected.append(item)

    if not any(item["format_match"] for item in selected):
        gap = True
    # A launch date or an event audience cannot establish suitability.
    facets = [
        (r"肤质", r"肤质|干性肌|油性肌|敏感肌"),
        (r"适用|适合.*人群", r"适用|适合|适宜|推荐人群"),
        (r"上市.*年|哪年上市", r"(?:19|20)\d{2}年.{0,20}上市|上市.{0,20}(?:19|20)\d{2}年"),
        (r"成分", r"成分|配方|原料"),
    ]
    required = [pattern for trigger, pattern in facets if re.search(trigger, query)]
    if required:
        named = re.match(r"(?:请问|请介绍|帮我查一下)?([一-龥A-Za-z0-9]{2,20}?(?:精华|面霜|乳液|面膜|饮品|胶囊|净水器|片|粉))", query)
        matching = [
            item for item in selected
            if (not named or named[1] in item["snippet"]) and all(re.search(p, item["snippet"]) for p in required)
        ]
        if matching:
            selected = matching
        else:
            gap = True

    audit["gap"] = bool(gap)
    if gap and re.search("适用|效果|功效|肤质|成分|年份|上市|人群|卖点|搭配", query):
        audit["material_ids"] = [item["id"] for item in selected[:3]]
        references = [f"{i}. **{item['material_title']}** [CMS {item['article_id']}]" for i, item in enumerate(selected[:3], 1)]
        missing = next((label for label in ("肤质", "人群", "成分", "上市年份", "卖点", "搭配") if label in query), "产品信息")
        return "\n\n".join([
            f"> 核心结论：现有资料不足以核实所问的{missing}。请先核对产品全名、版本和正式产品说明，不能从活动记录或相似产品推断。",
            "## 可继续核对的物料线索", *references, "## 使用与时效边界", boundary_notice,
        ])
    if re.search(r"开场|致辞", query) and re.search("PPT|课件|幻灯", query, re.I):
        from app.material_index import attachment_match
        if gap or not any(
            attachment_match(a, "ppt") and re.search("开场|致辞", a["name"])
            for m in selected for a in m["attachments"]
        ):
            audit["gap"] = True
            return "\n\n".join([
                "> 核心结论：未核实有符合主题的开场课件。下面的提纲可用于自拟开场。",
                "## AM 自拟开场提纲（非原课件）",
                "1. 欢迎页　欢迎各位。今天大家最希望带走一个什么问题的答案？请先写下来。",
                "2. 互动页　请用一句话分享最近遇到的困惑。主持人归纳共性问题，和讲师确认本次能覆盖的范围。",
                "3. 引入页　请讲师结合课程目标回应大家的期待。结束前再看开场写下的问题，确认下一步。",
                *_materials(selected, boundary_notice, audit),
            ])
    summary = (
        "仅找到邻近主题的资料，无法确认完全符合所问内容或版本。" if gap
        else f"建议先查看《{selected[0]['material_title'].strip('《》')}》，再核对原文及附件。"
    )
    return "\n\n".join(["> 核心结论：" + summary, *_materials(selected, boundary_notice, audit)])


def _render_case_answer(diagnosis, experiences, materials, meta, plan, indices, gap,
                        user_message, filter_note, boundary_notice, audit) -> str:
    intent = diagnosis["intent"]
    query = diagnosis.get("query") or user_message
    hf = diagnosis["hard_filters"]

    ordered = [experiences[i] for i in indices]
    target = 5 if re.search("分别|各自|逐一", query) else 4
    candidates = prioritized(experiences, query) if (not ordered and (intent == "compare" or actionable(query))) else experiences
    chosen = _select(ordered or candidates, list(range(len(ordered))), intent, target)
    groups = list(dict.fromkeys(e["side"] for e in experiences if e["side"])) if intent in ("advise", "topic") else []
    if groups:
        chosen = [next(e for e in ordered + experiences if e["side"] == group) for group in groups]
    if intent == "compare" and ordered:
        missing = set(e["side"] for e in experiences) - set(e["side"] for e in chosen)
        if missing:
            chosen = _select(experiences, indices, intent, 4)
            gap = True

    if not materials and not boundary_notice:
        contrasts = plan.get("contrasts")
        if intent == "compare" and isinstance(contrasts, dict):
            for i, evidence in enumerate(experiences):
                anchor = contrasts.get(str(i))
                if (isinstance(anchor, str) and 4 <= len(anchor) <= 35
                        and anchor in evidence["evidence_quote"] and not re.search(r"[\n\[\]#*<>]|CASE", anchor)):
                    evidence["contrast"] = anchor
        brief = grounded_brief(diagnosis, chosen, meta, filter_note, audit)
        if brief is not None:
            return brief

    audit["selected"] = [{k: e[k] for k in ("case_id", "field", "offset", "leader")} for e in chosen]
    leaders = {n for m in meta.values() for n in m.get("members", [])}
    tips, dropped = [], 0
    raw_tips = plan.get("coaching", [])
    if isinstance(raw_tips, list):
        for item in raw_tips:
            text, refs = _validated_tip(item, experiences, leaders, single_ref=True)
            if text and refs and experiences[refs[0]] in chosen and experiences[refs[0]]["field"] == "content":
                tips.append((text, experiences[refs[0]]))
            else:
                dropped += 1
    focus, refs = _validated_tip(plan.get("focus"), experiences, leaders)
    valid_refs = [i for i in refs if experiences[i] in chosen and experiences[i]["field"] == "content"]
    if not focus or not valid_refs or not _grounded_tip(focus, [experiences[i]["evidence_quote"] for i in valid_refs]):
        focus = ""
    audit["dropped_tips"] = dropped
    audit["focus_grounded"] = bool(focus)

    bodies = [e for e in chosen if e["field"] == "content" and e["has_full_text"]]
    coach = bodies and actionable(query) and (not gap or audit["mode"] == "extractive")
    if coach:
        guide = guide_for(query, bodies)
        custom_discussion = _model_discussion(plan, leaders, guide, query, user_message or query)
        plan_summary = ""
        if not focus and audit.get("mode") == "model_selection":
            cand = _safe_plan_text(plan.get("plan_summary"), leaders, min_len=10, max_len=140)
            q_terms = _content_bigrams(query)
            if cand and (not q_terms or bool(q_terms & _content_bigrams(cand))):
                plan_summary = cand
        lines = ["> 核心结论：" + (focus or plan_summary or guide.focus)]
        if filter_note:
            lines.append(filter_note)
        if groups:
            lines.append("## 分组辅导重点")
            for source in bodies:
                label = re.sub(r"[\n\r#*<>\[\]]", "", source["side"])[:40]
                tip = next((text for text, e in tips if e == source), None) or guide_for("", [source]).check
                lines.append(f"- **{label}**　{tip} {_ref(source)}")
        elif tips:
            lines.append("## 给 AM 的赋能建议")
            for i, (tip, source) in enumerate(tips[:5], 1):
                lines.append(f"{i}. {tip} {_ref(source)}")
        else:
            specific = intent == "person" or bool(hf.get("case_ids"))
            ideas = [] if guide is RISKS else list(transfers(bodies, query, include_action=specific))
            if ideas:
                lines.append("## 可借鉴的做法")
                lines.extend(f"- {idea} {_ref(source)}" for idea, source in ideas[:2])
            elif specific:
                lines.append("原档里暂时没有展开写具体操作细节，下面先给你几条通用的辅导切入思路（注：这部分是顾问建议，不代表原档当事人采用过这些步骤）：")
            elif audit["mode"] == "model_selection":
                lines.append("这几段原档摘录里的实操细节不算特别全，下面结合常见经验给你理了一套可讨论的辅导思路：")
        if custom_discussion:
            lines.extend(custom_discussion)
            audit["coaching"] = "model_plan"
        else:
            lines.extend(discussion(guide, query, user_message or query))
            audit["coaching"] = "discussion"
    else:
        if groups:
            summary = "可对照各群组分别服务的对象和具体做法。"
        elif not chosen:
            summary = "没有检索到可直接引用的案例依据。"
        elif not bodies and actionable(query):
            summary = "库里目前只收录了相关案例的仅简介内容，暂时没有完整正文，先把能确认的背景整理给你；如果想看具体落地步骤，可以换一个有完整正文的同主题案例继续找。"
        elif gap and audit["mode"] == "model_selection":
            summary = "以下是相近档案中的可核实片段，尚不足以确认问题中的全部条件。"
        else:
            first = chosen[0]
            summary = ("原档摘录　" + ("（仅简介）" if not first["has_full_text"] else "")
                       + first["evidence_quote"] + " " + _ref(first))
        lines = ["> 核心结论：" + summary]
        if filter_note:
            lines.append(filter_note)

    displayed = chosen[1:] if lines[0].startswith("> 核心结论：原档摘录") else chosen
    if displayed:
        lines.append("## 案例原档摘录")
    for i, e in enumerate(displayed, 1):
        m = meta[e["case_id"]]
        kind = "仅简介" if not e["has_full_text"] else "简介" if e["field"] == "intro" else "正文"
        details = " · ".join(s for s in [m.get("city"), m.get("city_tier"), m.get("rank_current")] if s)
        title = (e["side"] or e["leader"]) if e["leader"] != "未署名" else (m["title"] or "案例档案")
        if not e["side"] and "、" in e["leader"]:
            title = "联合案例"
        lines.append(f"{i}. **{title}**  {kind}  {details} {_ref(e)}\n原文依据：{e['evidence_quote']}")
    if materials:
        lines.extend(_materials(materials, boundary_notice, audit))
    elif boundary_notice:
        lines.extend(["## 使用与时效边界", boundary_notice])
    return "\n\n".join(lines)


async def generate_answer(diagnosis, experiences, materials, case_meta=None, user_message="", history=None,
                          filter_note="", boundary_notice="", wiki_refs=None, audit=None):
    if audit is None:
        audit = {}
    audit.update(mode="rules", selected=[], material_ids=[])
    intent = diagnosis["intent"]
    query = diagnosis.get("query") or user_message
    hf = diagnosis["hard_filters"]

    if hf.get("is_live_activity") or ("读取暂时失败" in boundary_notice and not experiences):
        return boundary_notice
    if intent == "chat":
        return await _render_chat_reply(query, audit)
    if intent == "vague":
        card = build_clarify_card(diagnosis)
        audit["clarify_card"] = card
        return render_clarify_markdown(card)
    if not experiences and not materials:
        return _human_no_match_reply(filter_note, boundary_notice)

    meta = {c["case_id"]: c for c in case_meta or []}
    if intent == "person":
        shortcut = _render_person_shortcut(query, experiences, meta, audit)
        if shortcut is not None:
            return shortcut

    primary = materials if intent == "material" else experiences
    # Online natural conversational mode (non-streaming path, matching streaming UX)
    if get_settings().online and primary:
        messages = _build_conversational_messages(
            diagnosis, experiences, materials, meta,
            user_message=user_message, history=history,
            filter_note=filter_note, boundary_notice=boundary_notice, wiki_refs=wiki_refs,
        )
        try:
            raw = await chat_completion(messages, json_mode=False, temperature=0.45)
            text = (raw or "").strip()
            # Keep backwards-compatibility if caller/test returns a legacy JSON selection plan
            if text.startswith("{"):
                try:
                    plan = json.loads(text)
                    if isinstance(plan, dict) and isinstance(plan.get("selected"), list):
                        audit["mode"] = "model_selection"
                        indices = list(dict.fromkeys(
                            i for i in plan.get("selected", []) if type(i) is int and 0 <= i < len(primary)
                        ))
                        gap = not indices or plan.get("gap", False)
                        audit["gap"] = bool(gap)
                        if intent == "material":
                            return _render_material_answer(query, materials, plan, indices, gap, boundary_notice, audit)
                        return _render_case_answer(
                            diagnosis, experiences, materials, meta, plan, indices, gap,
                            user_message, filter_note, boundary_notice, audit,
                        )
                except ValueError:
                    pass
            if text:
                allowed_ids = {e["case_id"].upper() for e in experiences}
                cleaned = _sanitize_case_citations(text, allowed_ids).strip()
                if cleaned:
                    _finalize_conversational_audit(cleaned, intent, experiences, materials, wiki_refs, audit)
                    return cleaned
        except (ValueError, KeyError):
            plan = await _request_model_plan(query, intent, primary, audit, wiki_refs=wiki_refs)
            if plan:
                indices = list(dict.fromkeys(
                    i for i in plan.get("selected", []) if type(i) is int and 0 <= i < len(primary)
                ))
                gap = not indices or plan.get("gap", False)
                audit["gap"] = bool(gap)
                if intent == "material":
                    return _render_material_answer(query, materials, plan, indices, gap, boundary_notice, audit)
                return _render_case_answer(
                    diagnosis, experiences, materials, meta, plan, indices, gap,
                    user_message, filter_note, boundary_notice, audit,
                )
        except Exception as exc:
            audit.update(mode="extractive", reason=type(exc).__name__)

    plan = {}
    if not audit.get("reason"):
        audit.update(mode="extractive", reason="offline" if primary else "no_cases")
    indices = []
    gap = True
    audit["gap"] = bool(gap)

    if intent == "material":
        return _render_material_answer(query, materials, plan, indices, gap, boundary_notice, audit)
    return _render_case_answer(
        diagnosis, experiences, materials, meta, plan, indices, gap,
        user_message, filter_note, boundary_notice, audit,
    )


async def generate_answer_stream(diagnosis, experiences, materials, case_meta=None, user_message="", history=None,
                                 filter_note="", boundary_notice="", wiki_refs=None, audit=None):
    if audit is None:
        audit = {}
    intent = diagnosis.get("intent") or "advise"
    query = diagnosis.get("query") or user_message
    hf = diagnosis.get("hard_filters") or {}

    # True token-by-token streaming for chitchat
    if intent == "chat" and get_settings().online:
        audit.update(mode="rules", selected=[], material_ids=[])
        emitted = False
        try:
            async for delta in chat_completion_stream(
                [{"role": "system", "content": CHAT_PROMPT}, {"role": "user", "content": query}],
                temperature=0.45,
            ):
                if delta:
                    emitted = True
                    audit["mode"] = "model_chat"
                    yield delta
            if emitted:
                return
        except Exception as exc:
            audit["reason"] = type(exc).__name__
            if emitted:
                return

    # True token-by-token conversational streaming for real online knowledge queries
    meta = {c["case_id"]: c for c in case_meta or []}
    can_stream_conv = (
        get_settings().online
        and intent in ("person", "compare", "topic", "advise", "material")
        and not hf.get("is_live_activity")
        and bool(experiences or materials)
        and not (intent == "person" and _render_person_shortcut(query, experiences, meta, {}) is not None)
    )
    if can_stream_conv:
        audit.update(mode="rules", selected=[], material_ids=[])
        messages = _build_conversational_messages(
            diagnosis, experiences, materials, meta,
            user_message=user_message, history=history,
            filter_note=filter_note, boundary_notice=boundary_notice, wiki_refs=wiki_refs,
        )
        allowed_ids = {e["case_id"].upper() for e in experiences}
        pending = ""
        emitted_parts = []
        try:
            async for delta in chat_completion_stream(messages, temperature=0.45):
                if not delta:
                    continue
                pending += delta
                tail = _PARTIAL_CITE_TAIL_RE.search(pending)
                if tail:
                    flush_raw = pending[: tail.start()]
                    pending = pending[tail.start():]
                else:
                    flush_raw = pending
                    pending = ""
                if flush_raw:
                    safe_chunk = _sanitize_case_citations(flush_raw, allowed_ids)
                    if safe_chunk:
                        emitted_parts.append(safe_chunk)
                        yield safe_chunk
            if pending:
                safe_tail = _sanitize_case_citations(pending, allowed_ids)
                if safe_tail:
                    emitted_parts.append(safe_tail)
                    yield safe_tail
            full_text = "".join(emitted_parts).strip()
            if full_text:
                _finalize_conversational_audit(full_text, intent, experiences, materials, wiki_refs, audit)
                return
        except Exception as exc:
            audit["reason"] = type(exc).__name__
            if emitted_parts:
                full_text = "".join(emitted_parts).strip()
                _finalize_conversational_audit(full_text, intent, experiences, materials, wiki_refs, audit)
                return

    # Offline / deterministic fallback (clarify cards, live-activity boundary, zero-match, offline demo)
    answer = await generate_answer(
        diagnosis, experiences, materials, case_meta,
        user_message=user_message, history=history,
        filter_note=filter_note, boundary_notice=boundary_notice, wiki_refs=wiki_refs, audit=audit,
    )
    for line in answer.splitlines(keepends=True):
        yield line
