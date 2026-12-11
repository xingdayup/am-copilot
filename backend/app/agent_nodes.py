import asyncio
from typing import Dict, Any, List

from app.agent_state import AgentState
from app.database import get_conn
from app.diagnosis import diagnose
from app.generation import generate_answer
from app.retrieval.index import load_hybrid_index
from app.retrieval.person import lookup_person


MAX_BUDGET = 3


async def diagnose_node(state: AgentState) -> AgentState:
    diagnosis = await diagnose(state["user_message"])
    state["diagnosis"] = diagnosis
    state["intent"] = diagnosis.get("intent", "advise")
    state["core_problems"] = diagnosis.get("core_problems", [])[:3]
    state["trace"].append({"step": "diagnose", "detail": diagnosis})
    return state


async def retrieve_node(state: AgentState) -> AgentState:
    hybrid_index = await load_hybrid_index()
    all_experiences = []
    case_meta = []
    intent = state.get("intent", "advise")
    diagnosis = state["diagnosis"] or {}
    hard_filters = diagnosis.get("hard_filters", {}) or {}

    # Build queries from intent
    queries = []
    if intent == "person":
        person_name = hard_filters.get("person_name", "")
        if person_name:
            cases = lookup_person(person_name)
            case_meta = [
                {
                    "case_id": c["id"],
                    "title": c["title"],
                    "leader": c["leader"],
                    "city": c["city"],
                    "city_tier": c["city_tier"],
                    "rank_current": c["rank_current"],
                }
                for c in cases
            ]
            # Retrieve experiences for all matching cases
            case_ids = [c["id"] for c in cases]
            if case_ids:
                with get_conn() as conn:
                    rows = conn.execute(
                        f"SELECT e.*, s.text, s.segment_title, c.leader FROM experiences e JOIN segments s ON e.segment_id = s.id JOIN cases c ON s.case_id = c.id WHERE s.case_id IN ({','.join('?' * len(case_ids))})",
                        case_ids,
                    ).fetchall()
                for r in rows:
                    all_experiences.append(_row_to_exp(r))
    elif intent == "topic":
        topic = hard_filters.get("topic", state["user_message"])
        queries = [topic]
    elif intent == "compare":
        names = hard_filters.get("compare", [])
        queries = [state["user_message"]] + names
    else:
        queries = state["core_problems"]

    for q in queries:
        seg_ids = await hybrid_index.search(q, k=5)
        if not seg_ids:
            continue
        placeholders = ",".join("?" * len(seg_ids))
        with get_conn() as conn:
            rows = conn.execute(
                f"SELECT e.*, s.text, s.segment_title, c.leader FROM experiences e JOIN segments s ON e.segment_id = s.id JOIN cases c ON s.case_id = c.id WHERE e.segment_id IN ({placeholders})",
                seg_ids,
            ).fetchall()
        for r in rows:
            all_experiences.append(_row_to_exp(r))

    # Deduplicate by experience id
    seen = set()
    unique = []
    for e in all_experiences:
        if e["insight"] not in seen:
            seen.add(e["insight"])
            unique.append(e)

    state["retrieved_experiences"] = unique[:10]
    state["case_meta"] = case_meta[:10]

    # Attach material hints for retrieved cases
    from app.material_index import get_materials_for_cases
    case_ids = list({e["case_id"] for e in unique if e.get("case_id")})
    materials = get_materials_for_cases(case_ids)
    state["materials"] = materials

    state["trace"].append({
        "step": "retrieve",
        "detail": {"count": len(unique), "intent": intent, "materials": len(materials)},
    })
    state["budget"] -= 1
    return state


def _row_to_exp(r):
    return {
        "problem": r["problem"],
        "insight": r["insight"],
        "source_case_id": r["case_id"],
        "case_id": r["case_id"],
        "leader": r["leader"],
        "perspective": r["perspective"],
        "evidence_quote": r["evidence_quote"],
    }


async def generate_node(state: AgentState) -> AgentState:
    answer = await generate_answer(
        state["diagnosis"],
        state["retrieved_experiences"],
        state["materials"],
        state.get("case_meta") or [],
    )
    state["answer"] = answer
    state["trace"].append({"step": "generate", "detail": {"length": len(answer)}})
    return state
