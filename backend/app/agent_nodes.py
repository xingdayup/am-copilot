import sqlite3
from typing import Any, Dict, List, Optional, TypedDict

from app.diagnosis import diagnose
from app.industry import industry_section
from app.generation import generate_answer
from app.material_multimodal import search_material_library
from app.retrieval.archive import retrieve_cases
from app.wiki_store import match_wiki_pages


class AgentState(TypedDict, total=False):
    conversation_id: Optional[str]
    user_message: str
    history: List[Dict[str, Any]]
    diagnosis: Optional[Dict[str, Any]]
    intent: Optional[str]
    core_problems: List[str]
    retrieved_experiences: List[Dict[str, Any]]
    case_meta: List[Dict[str, Any]]
    materials: List[Dict[str, Any]]
    wiki_refs: List[Dict[str, Any]]
    filter_note: str
    boundary_notice: str
    public_section: str
    answer: Optional[str]
    trace: List[Dict[str, Any]]
    budget: int


async def diagnose_node(state: AgentState) -> AgentState:
    plan = await diagnose(state["user_message"], history=state.get("history"))
    state.update(diagnosis=plan, intent=plan["intent"], core_problems=plan["core_problems"])
    state["trace"].append({"step": "diagnose", "detail": plan})
    return state


async def retrieve_node(state: AgentState) -> AgentState:
    plan = state["diagnosis"]
    intent, hf = plan["intent"], plan["hard_filters"]
    calls, cases, evidence, materials = [], [], [], []
    note = boundary = ""
    degraded = False
    strategy = {"material": "material_library", "person": "person_exact_scoped",
                "compare": "compare_balanced", "vague": "ask_clarification",
                "chat": "direct_chat"}.get(intent, "archive_search")
    stop = "evidence_ready"
    try:
        if hf.get("is_live_activity"):
            stop = "no_live_source"
            boundary = "手头的资料库主要沉淀的是历史案例和往期物料，暂时查不到近期的实时排期、名额和报名入口，建议直接在公司官方活动平台确认。如果你想参考往期同类活动的策划方案或配套 PPT，我可以马上帮你找。"
        elif intent == "chat":
            stop = "direct_chat"
        elif intent == "vague":
            stop = "clarification"
        else:
            if intent != "material":
                cases, evidence, note, degraded = await retrieve_cases(plan, calls)
            if intent == "material" or hf.get("cross_source"):
                topic = hf.get("topic") or plan["query"]
                extra = " ".join(plan["core_problems"])
                materials = search_material_library(plan["query"], limit=5, terms=plan.get("terms"), extra=extra)
                calls.append({
                    "tool": "search_material_library",
                    "params": {"query": plan["query"], "topic": topic, "extra": extra, "limit": 5},
                    "result": [{"id": m["id"], "kind": m["kind"], "title": m["material_title"]} for m in materials],
                })
                boundary = "以上资料来自官方物料库（可点击查看全文、下载原件或浏览高清海报），对外使用时请核对公司最新正式版本。"
            if not evidence and not materials:
                stop = "no_match"
            elif note and "未能唯一" in note:
                stop = "partial_match"
    except (OSError, ValueError, TimeoutError, sqlite3.Error) as error:
        calls.append({"tool": "search_material_library" if intent == "material" or cases else "search_cases",
                      "error": type(error).__name__})
        stop = "tool_failure"
        boundary = "资料读取暂时失败，已停止本次检索。请稍后重试。"
    if stop in ("evidence_ready", "no_match"):
        state["public_section"] = await industry_section(plan, calls)
    wiki_refs = match_wiki_pages(plan, cases, limit=2) if stop in ("evidence_ready", "partial_match") else []
    public_wiki_refs = [{k: v for k, v in w.items() if k != "prompt_digest"} for w in wiki_refs]
    state.update(retrieved_experiences=evidence, case_meta=cases, materials=materials,
                 wiki_refs=wiki_refs, filter_note=note, boundary_notice=boundary)
    filter_mode = "none"
    if any(hf.get(k) for k in ("rank", "city", "city_tier")):
        if not cases:
            filter_mode = "no_match"
        elif any(c.get("filter_relaxed") for c in cases):
            filter_mode = "relaxed"
        else:
            filter_mode = "strict"
    state["trace"].append({"step": "retrieve", "detail": {
        "count": len(evidence), "selected": len(evidence), "intent": intent, "strategy": strategy,
        "filter_mode": filter_mode, "degraded_bm25": degraded, "materials": len(materials),
        "cases": len(cases), "wiki_refs": public_wiki_refs, "calls": calls, "evidence": evidence, "stop": stop,
    }})
    state["budget"] -= len(calls)
    return state


async def generate_node(state: AgentState) -> AgentState:
    audit = {}
    state["answer"] = await generate_answer(
        state["diagnosis"],
        state["retrieved_experiences"],
        state["materials"],
        state["case_meta"],
        user_message=state["user_message"],
        history=state.get("history"),
        filter_note=state["filter_note"],
        boundary_notice=state["boundary_notice"],
        wiki_refs=state.get("wiki_refs") or [],
        audit=audit,
    )
    if state.get("public_section"):
        state["answer"] += "\n\n" + state["public_section"]
    state["trace"].append({"step": "generate", "detail": {"length": len(state["answer"]), **audit}})
    return state
