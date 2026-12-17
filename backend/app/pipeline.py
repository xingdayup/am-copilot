import time
from typing import List, Dict, Any

from app.agent_nodes import diagnose_node, retrieve_node
from app.agent_state import AgentState
from app.generation import generate_answer_stream
from app.graph import build_graph
from app.models import ChatRequest, ChatResponse, Diagnosis
from app.state import store
from app.tracing import TraceLogger


def _initial_state(conversation_id: str, user_message: str, history: List[Dict[str, Any]]) -> AgentState:
    return AgentState(
        conversation_id=conversation_id,
        user_message=user_message,
        history=history,
        diagnosis=None,
        intent=None,
        core_problems=[],
        retrieved_experiences=[],
        case_meta=[],
        materials=[],
        filter_note="",
        boundary_notice="",
        answer=None,
        trace=[],
        budget=4,
    )


async def run_chat(req: ChatRequest) -> ChatResponse:
    conv = store.get_or_create(req.conversation_id)
    trace_logger = TraceLogger()
    initial_state = _initial_state(conv.conversation_id, req.message, conv.turns[-3:])

    graph = build_graph()
    final_state = await graph.ainvoke(initial_state)

    conv.turns.append({
        "role": "user",
        "message": req.message,
        "answer": final_state["answer"],
        "clarify": final_state["intent"] == "vague",
    })
    conv.last_diagnosis = final_state["diagnosis"]

    for step in final_state["trace"]:
        trace_logger.log(step["step"], step["detail"])

    return ChatResponse(
        conversation_id=conv.conversation_id,
        answer=final_state["answer"],
        diagnosis=Diagnosis(**{
            "intent": final_state["intent"],
            "core_problems": final_state["diagnosis"].get("core_problems", []),
            "strengths": final_state["diagnosis"].get("strengths", []),
            "hard_filters": final_state["diagnosis"].get("hard_filters", {}),
        }),
        trace=trace_logger.to_dict(),
    )


async def run_chat_stream(req: ChatRequest):
    """Async generator emitting (event_name, payload_dict) tuples for SSE."""
    t0 = time.perf_counter()
    conv = store.get_or_create(req.conversation_id)
    state = _initial_state(conv.conversation_id, req.message, conv.turns[-3:])

    # 1. Diagnosis
    state = await diagnose_node(state)
    yield "step", dict(state["trace"][-1], status="done")

    # 2. Retrieval
    state = await retrieve_node(state)
    yield "step", {
        **state["trace"][-1],
        "status": "done",
        "case_meta": state.get("case_meta") or [],
        "materials": state.get("materials") or [],
        "filter_note": state.get("filter_note") or "",
        "boundary_notice": state.get("boundary_notice") or "",
    }

    # 3. Streaming generation
    chunks = []
    audit = {}
    async for delta in generate_answer_stream(
        state["diagnosis"],
        state["retrieved_experiences"],
        state["materials"],
        state.get("case_meta") or [],
        user_message=state["user_message"],
        history=state.get("history"),
        filter_note=state.get("filter_note", ""),
        boundary_notice=state.get("boundary_notice", ""),
        audit=audit,
    ):
        chunks.append(delta)
        yield "token", {"text": delta}

    if state.get("public_section"):
        extra = "\n\n" + state["public_section"]
        chunks.append(extra)
        yield "token", {"text": extra}
    answer = "".join(chunks)
    elapsed = round(time.perf_counter() - t0, 2)
    state["answer"] = answer
    state["trace"].append({"step": "generate", "detail": {"length": len(answer), "elapsed": elapsed, **audit}})

    conv.turns.append({"role": "user", "message": req.message, "answer": answer, "clarify": state["intent"] == "vague"})
    conv.last_diagnosis = state["diagnosis"]

    yield "done", {
        "conversation_id": conv.conversation_id,
        "diagnosis": state["diagnosis"],
        "case_meta": state.get("case_meta") or [],
        "materials": state.get("materials") or [],
        "filter_note": state.get("filter_note") or "",
        "boundary_notice": state.get("boundary_notice") or "",
        "trace": {"steps": state["trace"], "total_elapsed": elapsed},
        "answer_length": len(answer),
    }
