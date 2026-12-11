import asyncio
from typing import Dict, Any, List

from app.agent_state import AgentState
from app.database import get_conn
from app.diagnosis import diagnose
from app.generation import generate_answer
from app.retrieval.index import load_hybrid_index


MAX_BUDGET = 3


async def diagnose_node(state: AgentState) -> AgentState:
    diagnosis = await diagnose(state["user_message"])
    state["diagnosis"] = diagnosis
    state["core_problems"] = diagnosis.get("core_problems", [])[:3]
    state["trace"].append({"step": "diagnose", "detail": diagnosis})
    return state


async def retrieve_node(state: AgentState) -> AgentState:
    hybrid_index = await load_hybrid_index()
    all_experiences = []
    for problem in state["core_problems"]:
        seg_ids = await hybrid_index.search(problem, k=5)
        if not seg_ids:
            continue
        placeholders = ",".join("?" * len(seg_ids))
        with get_conn() as conn:
            rows = conn.execute(
                f"SELECT e.*, s.text, s.segment_title, c.leader FROM experiences e JOIN segments s ON e.segment_id = s.id JOIN cases c ON s.case_id = c.id WHERE e.segment_id IN ({placeholders})",
                seg_ids,
            ).fetchall()
        for r in rows:
            all_experiences.append({
                "problem": r["problem"],
                "insight": r["insight"],
                "source_case_id": r["case_id"],
                "case_id": r["case_id"],
                "leader": r["leader"],
                "perspective": r["perspective"],
                "evidence_quote": r["evidence_quote"],
            })
    state["retrieved_experiences"] = all_experiences
    state["trace"].append({"step": "retrieve", "detail": {"count": len(all_experiences)}})
    state["budget"] -= 1
    return state


async def generate_node(state: AgentState) -> AgentState:
    answer = await generate_answer(state["diagnosis"], state["retrieved_experiences"], state["materials"])
    state["answer"] = answer
    state["trace"].append({"step": "generate", "detail": {"length": len(answer)}})
    return state
