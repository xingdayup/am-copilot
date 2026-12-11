import asyncio
from typing import Dict, Any, List

from app.agent_state import AgentState
from app.database import get_conn
from app.diagnosis import diagnose
from app.generation import generate_answer
from app.retrieval.index import load_hybrid_index
from app.retrieval.person import lookup_person, search_cases_by_keywords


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
        person_raw = hard_filters.get("person_name", "")
        # The LLM may return a list of names
        person_names = person_raw if isinstance(person_raw, list) else [person_raw]
        all_cases = []
        for person_name in person_names:
            if not person_name or not isinstance(person_name, str):
                continue
            all_cases.extend(lookup_person(person_name))
        # Deduplicate cases by id
        seen_cases = set()
        cases = []
        for c in all_cases:
            if c["id"] in seen_cases:
                continue
            seen_cases.add(c["id"])
            cases.append(c)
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
        # Question-specific hybrid search runs first so the most relevant
        # segments (e.g. a fact inside one particular case) are not crowded out
        # by the person's other experiences below.
        queries = [state["user_message"]]
        person_case_ids = [c["id"] for c in cases]
    elif intent == "topic":
        topic = hard_filters.get("topic", state["user_message"])
        if isinstance(topic, list):
            topic = " ".join(str(t) for t in topic)
        queries = [topic]
        person_case_ids = []
    elif intent == "compare":
        names = hard_filters.get("compare", [])
        if isinstance(names, str):
            names = [names]
        queries = [state["user_message"]] + list(names)
        person_case_ids = []
    else:
        queries = state["core_problems"]
        person_case_ids = []

    for q in queries:
        seg_ids = await hybrid_index.search(q, k=5)
        if not seg_ids:
            continue
        placeholders = ",".join("?" * len(seg_ids))
        with get_conn() as conn:
            rows = conn.execute(
                f"""SELECT s.id AS segment_id, s.case_id, s.doc_type, s.text, s.segment_title,
                           c.leader, e.problem, e.insight, e.perspective, e.evidence_quote
                    FROM segments s
                    JOIN cases c ON s.case_id = c.id
                    LEFT JOIN experiences e ON e.segment_id = s.id
                    WHERE s.id IN ({placeholders})""",
                seg_ids,
            ).fetchall()
        for r in rows:
            all_experiences.append(_row_to_exp(r))

    # For person queries, append the person's other experiences after the
    # question-specific hits, so a specific fact question is not crowded out.
    if person_case_ids:
        with get_conn() as conn:
            rows = conn.execute(
                f"""SELECT s.id AS segment_id, s.case_id, s.doc_type, s.text, s.segment_title,
                           c.leader, e.problem, e.insight, e.perspective, e.evidence_quote
                    FROM segments s
                    JOIN cases c ON s.case_id = c.id
                    LEFT JOIN experiences e ON e.segment_id = s.id
                    WHERE s.case_id IN ({','.join('?' * len(person_case_ids))})""",
                person_case_ids,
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

    # Case-level fallback: if no experiences were found, look for relevant case
    # documents (title/intro keyword match) so the answer can at least point to them.
    if not unique:
        keywords = []
        if intent in ("person", "compare"):
            person_raw = hard_filters.get("person_name", "") or hard_filters.get("compare", [])
            keywords = person_raw if isinstance(person_raw, list) else [person_raw]
        elif intent == "topic":
            topic = hard_filters.get("topic", "")
            keywords = [topic] if isinstance(topic, str) else list(topic or [])
            keywords += state.get("core_problems") or []
        else:
            keywords = state.get("core_problems") or [state["user_message"]]

        fallback = search_cases_by_keywords([k for k in keywords if k])
        for c in fallback:
            if any(m["case_id"] == c["id"] for m in case_meta):
                continue
            case_meta.append({
                "case_id": c["id"],
                "title": c["title"],
                "leader": c["leader"] or "",
                "city": "",
                "city_tier": "",
                "rank_current": "",
            })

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
    # LEFT JOIN: segments without extracted experiences (intro_only facts)
    # are returned as citable原文片段, never as inferred insights.
    if not r["insight"]:
        text = (r["text"] or "").strip()
        return {
            "problem": f"{r['segment_title'] or '原文片段'}（仅简介事实，未提取做法）",
            "insight": text[:200],
            "source_case_id": r["case_id"],
            "case_id": r["case_id"],
            "leader": r["leader"],
            "perspective": "原文",
            "evidence_quote": text[:80],
        }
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
