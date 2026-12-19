import sqlite3

from app.agent_state import AgentState
from app.diagnosis import diagnose
from app.industry import industry_section
from app.generation import generate_answer
from app.material_index import search_materials
from app.retrieval.archive import retrieve_cases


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
    strategy = {"material": "cms_materials", "person": "person_exact_scoped",
                "compare": "compare_balanced", "vague": "ask_clarification",
                "chat": "direct_chat"}.get(intent, "archive_search")
    stop = "evidence_ready"
    try:
        if hf.get("is_live_activity"):
            stop = "no_live_source"
            boundary = "内部资料只包含历史活动，没有实时排期、名额和报名状态。请通过公司官方活动平台核实，或改查历史活动方案。"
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
                materials = search_materials(plan["query"], limit=5, terms=plan.get("terms"), extra=extra)
                calls.append({"tool": "search_materials", "params": {"query": plan["query"], "topic": topic,
                              "extra": extra, "limit": 5}, "result": [m["id"] for m in materials]})
                if materials:
                    calls.append({"tool": "get_material_detail", "params": {"ids": [m["id"] for m in materials]},
                                  "result": [{"id": m["id"], "quotes": m["quotes"],
                                              "attachments": [a["name"] for a in m["attachments"]]} for m in materials]})
                boundary = "物料来自内部 CMS，未核实当前版本和访问权限。活动资料仅供历史参考。"
            if not evidence and not materials:
                stop = "no_match"
            elif note and "未能唯一" in note:
                stop = "partial_match"
    except (OSError, ValueError, TimeoutError, sqlite3.Error) as error:
        calls.append({"tool": "search_materials" if intent == "material" or cases else "search_cases",
                      "error": type(error).__name__})
        stop = "tool_failure"
        boundary = "资料读取暂时失败，已停止本次检索。请稍后重试。"
    if stop in ("evidence_ready", "no_match"):
        state["public_section"] = await industry_section(plan, calls)
    state.update(retrieved_experiences=evidence, case_meta=cases, materials=materials,
                 filter_note=note, boundary_notice=boundary)
    filter_mode = "none"
    if any(hf.get(k) for k in ("rank", "city", "city_tier")):
        filter_mode = "strict" if cases else "no_match"
    state["trace"].append({"step": "retrieve", "detail": {
        "count": len(evidence), "selected": len(evidence), "intent": intent, "strategy": strategy,
        "filter_mode": filter_mode, "degraded_bm25": degraded, "materials": len(materials),
        "cases": len(cases), "calls": calls, "evidence": evidence, "stop": stop,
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
        audit=audit,
    )
    if state.get("public_section"):
        state["answer"] += "\n\n" + state["public_section"]
    state["trace"].append({"step": "generate", "detail": {"length": len(state["answer"]), **audit}})
    return state
