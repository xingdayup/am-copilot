"""Primary conversational answer generator (streaming + non-streaming) with concise offline fallback."""
import re

from app.clarify import build_clarify_card, render_clarify_markdown
from app.config import get_settings
from app.llm_client import chat_completion, chat_completion_stream
from app.prompts import CHAT_PROMPT, build_conversational_prompt

__all__ = [
    "generate_answer",
    "generate_answer_stream",
    "_build_conversational_messages",
]

_OFFLINE_CHAT_INTRO = (
    "你好！我是 **AM Copilot**，你的安利属地备课与辅导伙伴。\n\n"
    "平时备课或辅导 ABO 前，你可以直接找我聊这几件事：\n"
    "- **查一线实战案例**：按业务卡点、主题、城市或职级筛选真实领导人做法，每处事实都能点开核对原档；\n"
    "- **搜官方物料库**：检索 600+ 官方指南/话术整文档与 400+ 宣传海报长图（支持看全文、下载原件、以图搜海报）；\n"
    "- **一起理辅导思路**：结合真实案例与方法论百科帮你打磨沟通切入点、辅导动作和复盘问题。\n\n"
    "你想先从哪块聊起？比如直接问我“三线城市 EM 以下怎么用读书会吸引新朋友？”或者“帮我找读书会海报和落地指南”都可以。"
)

_CITE_ID_RE = re.compile(
    r"(?:[\[【]\s*(CASE[A-Z0-9]+)\s*(?:[|｜]\s*[^\]】]+?)?\s*[\]】])|\b(CASE\d{4,}|CASE[A-F0-9]{8})\b",
    re.I,
)
_PARTIAL_CITE_TAIL_RE = re.compile(r"(?:[\[【][^\[\]【】]{0,48}|CASE[A-Z0-9]{0,12})$", re.I)


def _ref(e: dict) -> str:
    return f"[{e['case_id']} | {e['leader']} | 原文]"


def _sanitize_case_citations(text: str, allowed_ids: set) -> str:
    """Keep verified [CASE_ID] citations intact and quietly strip any ungrounded/hallucinated IDs."""
    if not text:
        return ""

    def _replace(match):
        cid = (match.group(1) or match.group(2) or "").strip().upper()
        return match.group(0) if cid in allowed_ids else ""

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

    for turn in (history or [])[-2:]:
        if not isinstance(turn, dict):
            continue
        u_msg = str(turn.get("message") or "").strip()
        a_msg = str(turn.get("answer") or "").strip()
        if u_msg:
            messages.append({"role": "user", "content": u_msg[:300]})
        if a_msg:
            messages.append({"role": "assistant", "content": a_msg[:420]})

    sections = [f"当前提问：{query}"]
    if diagnosis.get("query") and diagnosis["query"].strip() != query.strip():
        sections.append(f"结合上下文理解后的完整问题：{diagnosis['query']}")
    terms = diagnosis.get("terms") or []
    if terms:
        term_lines = [f"- {t['term']}：{t['meaning']}" for t in terms[:6] if t.get("term") and t.get("meaning")]
        if term_lines:
            sections.append("【提问涉及的安利内部术语（仅供准确理解，请勿生硬复述定义）】\n" + "\n".join(term_lines))
    if filter_note:
        sections.append(f"本次条件筛选说明：{filter_note}")

    if experiences:
        ev_lines = []
        for idx, e in enumerate(experiences[:10], 1):
            m = meta.get(e["case_id"], {})
            kind = "仅简介" if not e.get("has_full_text") else ("简介" if e.get("field") == "intro" else "正文")
            rank_label = m.get("rank_current") or ""
            rank_idx = m.get("rank_idx") or 0
            if rank_label and rank_idx > 0:
                rank_label = f"{rank_label}(第{rank_idx}/21级)"
            relaxed_tag = "放宽参考" if m.get("filter_relaxed") else ""
            profile = " · ".join(
                s for s in [relaxed_tag, e.get("side"), m.get("city"), m.get("city_tier"), rank_label] if s
            )
            head = f"{idx}. [{e['case_id']}] {e.get('leader') or '未署名'}（{kind}"
            if profile:
                head += f" · {profile}"
            head += f"）《{m.get('title') or e['case_id']}》"
            ev_lines.append(f"{head}\n   原档摘录：{e['evidence_quote']}")
        sections.append("【原档证据（事实与引用必须严格基于此，不可编造新编号）】\n" + "\n".join(ev_lines))

    if materials:
        mat_lines = []
        for idx, item in enumerate(materials[:5], 1):
            kind_label = "海报长图" if item.get("kind") == "poster" else f"官方文档/{(item.get('ext') or 'doc').upper()}"
            line = f"{idx}. [{kind_label}] 《{item['material_title']}》"
            locs = item.get("matched_locators") or []
            if locs:
                line += f"（命中 {item.get('hit_count', len(locs))} 处：{' / '.join(locs[:3])}）"
            if item.get("snippet"):
                line += f"\n   内容摘录：{item['snippet']}"
            mat_lines.append(line)
        sections.append("【官方物料库检索结果（用户可在右侧抽屉或左侧官方物料库直接阅读全文/下载原件/查看原图）】\n" + "\n".join(mat_lines))

    if wiki_refs and intent in ("advise", "topic"):
        wiki_lines = [
            f"- 《{w.get('title', '')}》：{w.get('summary', '')}\n{(w.get('prompt_digest') or '').strip()}"
            for w in wiki_refs[:2]
            if (w.get("prompt_digest") or "").strip()
        ]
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
        audit["material_ids"] = [m["id"] for m in materials[:4]]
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
            "\n\n可继续按主题检索文字做法，或前往左侧「物料库 → 海报长图」查找宣传原图。"
        )
    return None


def _select_offline_spans(experiences: list, intent: str, query: str) -> list:
    """Pick up to 4 representative, source-diverse spans for deterministic offline fallback."""
    if not experiences:
        return []
    target = 5 if re.search("分别|各自|逐一", query) else 4
    # Named group facets (e.g. 兴趣群 / 公益群) keep 1 span per group
    groups = list(dict.fromkeys(e.get("side") for e in experiences if e.get("side"))) if intent in ("advise", "topic") else []
    if groups:
        return [next(e for e in experiences if e.get("side") == g) for g in groups][:target]

    # Compare balances both sides fairly
    if intent == "compare":
        sides = list(dict.fromkeys(e.get("side") or e.get("leader") for e in experiences))
        picked, used = [], set()
        for _ in range(2):
            for side in sides:
                cand = next(
                    (e for e in experiences if (e.get("side") or e.get("leader")) == side and e["evidence_quote"] not in used),
                    None,
                )
                if cand and len(picked) < target:
                    picked.append(cand)
                    used.add(cand["evidence_quote"])
        return picked

    # Prefer full-text content spans first, 1 per case before taking a 2nd span
    ordered = sorted(experiences, key=lambda e: (not (e["field"] == "content" and e.get("has_full_text")),))
    picked, seen_cases, used = [], set(), set()
    for e in ordered:
        if e["case_id"] not in seen_cases and e["evidence_quote"] not in used:
            picked.append(e)
            seen_cases.add(e["case_id"])
            used.add(e["evidence_quote"])
            if len(picked) >= target:
                return picked
    for e in ordered:
        if e["evidence_quote"] not in used and sum(s["case_id"] == e["case_id"] for s in picked) < 2:
            picked.append(e)
            used.add(e["evidence_quote"])
            if len(picked) >= target:
                break
    return picked


def _render_materials_block(materials: list, boundary_notice: str, audit: dict) -> list:
    lines = ["## 官方物料库检索结果"]
    audit["material_ids"] = []
    for i, item in enumerate(materials[:4], 1):
        audit["material_ids"].append(item["id"])
        kind_label = "海报长图" if item.get("kind") == "poster" else (item.get("ext") or "文档").upper()
        locs = item.get("matched_locators") or []
        loc_part = f"（命中 {item.get('hit_count', len(locs))} 处 · {' / '.join(locs[:3])}）" if locs else ""
        lines.append(f"{i}. **{item['material_title']}** `[{kind_label}]`{loc_part}")
        if item.get("snippet"):
            lines.append("内容摘录：" + item["snippet"])
    if boundary_notice:
        lines.extend(["## 使用与时效边界", boundary_notice])
    return lines


def _render_offline_fallback(
    diagnosis: dict,
    experiences: list,
    materials: list,
    meta: dict,
    user_message: str,
    filter_note: str,
    boundary_notice: str,
    audit: dict,
) -> str:
    """Concise, strictly grounded offline/error fallback with zero hallucinated facts."""
    intent = diagnosis.get("intent") or "advise"
    query = diagnosis.get("query") or user_message

    if intent == "material":
        if not materials:
            return _human_no_match_reply(filter_note, boundary_notice)
        first = materials[0]
        kind_cn = "海报原图" if first.get("kind") == "poster" else "完整官方文件"
        lead = f"> 核心结论：已在官方物料库找到 {len(materials)} 份相关物料，建议优先查看《{first['material_title'].strip('《》')}》（可在右侧查看{kind_cn}或前往左侧物料库检索全文）。"
        return "\n\n".join([lead, *_render_materials_block(materials, boundary_notice, audit)])

    chosen = _select_offline_spans(experiences, intent, query)
    audit["selected"] = [{k: e[k] for k in ("case_id", "field", "offset", "leader")} for e in chosen]
    bodies = [e for e in chosen if e["field"] == "content" and e.get("has_full_text")]

    if not chosen and materials:
        return "\n\n".join(_render_materials_block(materials, boundary_notice, audit))
    if not chosen:
        return _human_no_match_reply(filter_note, boundary_notice)

    if intent == "compare":
        sides = list(dict.fromkeys(e.get("side") or e.get("leader") for e in chosen))
        summary = (
            f"已分别整理「{'」与「'.join(sides[:2])}」的原档依据，可对照双方做法与适用前提为 ABO 做取舍。"
            if len(sides) >= 2
            else "当前仅核实到其中一方的档案资料，先列出已有依据供参考。"
        )
    elif not bodies:
        summary = "库里目前仅收录了相关档案的「仅简介」内容，暂不推断具体操作步骤；下方列出可核实的原档简介供参考。"
    else:
        first = chosen[0]
        summary = f"已检索到 {len({e['case_id'] for e in chosen})} 份相关一线案例，核心原档摘录如下（当前为离线/直出模式，恢复在线模型后将提供自然对话分析）："
        if intent == "person":
            summary = f"已整理「{first['leader']}」的相关原档摘录，点击编号可核对完整档案。"

    lines = ["> 核心结论：" + summary]
    if filter_note:
        lines.append(filter_note)
    lines.append("## 案例原档摘录")
    for i, e in enumerate(chosen, 1):
        m = meta.get(e["case_id"], {})
        kind = "仅简介" if not e.get("has_full_text") else ("正文" if e["field"] == "content" else "简介")
        details = " · ".join(s for s in [m.get("city"), m.get("city_tier"), m.get("rank_current")] if s)
        title = (e.get("side") or e["leader"]) if e["leader"] != "未署名" else (m.get("title") or "案例档案")
        if not e.get("side") and "、" in (e.get("leader") or ""):
            title = "联合案例"
        lines.append(f"{i}. **{title}**  {kind}  {details} {_ref(e)}\n原文依据：{e['evidence_quote']}")

    if materials:
        lines.extend(_render_materials_block(materials, boundary_notice, audit))
    elif boundary_notice:
        lines.extend(["## 使用与时效边界", boundary_notice])
    return "\n\n".join(lines)


async def generate_answer(
    diagnosis,
    experiences,
    materials,
    case_meta=None,
    user_message="",
    history=None,
    filter_note="",
    boundary_notice="",
    wiki_refs=None,
    audit=None,
):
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
    if get_settings().online and primary:
        messages = _build_conversational_messages(
            diagnosis, experiences, materials, meta,
            user_message=user_message, history=history,
            filter_note=filter_note, boundary_notice=boundary_notice, wiki_refs=wiki_refs,
        )
        try:
            raw = await chat_completion(messages, json_mode=False, temperature=0.45)
            text = (raw or "").strip()
            if text:
                allowed_ids = {e["case_id"].upper() for e in experiences}
                cleaned = _sanitize_case_citations(text, allowed_ids).strip()
                if cleaned:
                    _finalize_conversational_audit(cleaned, intent, experiences, materials, wiki_refs, audit)
                    return cleaned
        except Exception as exc:
            audit.update(mode="extractive", reason=type(exc).__name__)

    if not audit.get("reason"):
        audit.update(mode="extractive", reason="offline" if primary else "no_cases")
    return _render_offline_fallback(
        diagnosis, experiences, materials, meta, user_message, filter_note, boundary_notice, audit,
    )


async def generate_answer_stream(
    diagnosis,
    experiences,
    materials,
    case_meta=None,
    user_message="",
    history=None,
    filter_note="",
    boundary_notice="",
    wiki_refs=None,
    audit=None,
):
    if audit is None:
        audit = {}
    intent = diagnosis.get("intent") or "advise"
    query = diagnosis.get("query") or user_message
    hf = diagnosis.get("hard_filters") or {}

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

    answer = await generate_answer(
        diagnosis, experiences, materials, case_meta,
        user_message=user_message, history=history,
        filter_note=filter_note, boundary_notice=boundary_notice, wiki_refs=wiki_refs, audit=audit,
    )
    for line in answer.splitlines(keepends=True):
        yield line
