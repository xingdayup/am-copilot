from typing import Optional

from app.agent_nodes import diagnose_node, retrieve_node
from app.agent_state import AgentState
from app.diagnosis import diagnose
from app.generation import generate_answer, generate_answer_stream
from app.graph import build_graph
from app.models import ChatRequest, ChatResponse, Diagnosis
from app.state import store
from app.tracing import TraceLogger


async def run_chat(req: ChatRequest) -> ChatResponse:
    conv = store.get_or_create(req.conversation_id)
    trace_logger = TraceLogger()

    initial_state = AgentState(
        conversation_id=conv.conversation_id,
        user_message=req.message,
        diagnosis=None,
        intent=None,
        core_problems=[],
        retrieved_experiences=[],
        case_meta=[],
        materials=[],
        answer=None,
        trace=[],
        budget=3,
    )

    graph = build_graph()
    final_state = await graph.ainvoke(initial_state)

    conv.turns.append({
        "role": "user",
        "message": req.message,
        "answer": final_state["answer"],
    })
    conv.last_diagnosis = final_state["diagnosis"]

    for step in final_state["trace"]:
        trace_logger.log(step["step"], step["detail"])

    return ChatResponse(
        conversation_id=conv.conversation_id,
        answer=final_state["answer"],
        diagnosis=Diagnosis(**final_state["diagnosis"]),
        trace=trace_logger.to_dict(),
    )


def _initial_state(conversation_id: str, user_message: str) -> AgentState:
    return AgentState(
        conversation_id=conversation_id,
        user_message=user_message,
        diagnosis=None,
        intent=None,
        core_problems=[],
        retrieved_experiences=[],
        case_meta=[],
        materials=[],
        answer=None,
        trace=[],
        budget=3,
    )


async def run_chat_stream(req: ChatRequest):
    """Async generator emitting (event_name, payload_dict) tuples for SSE."""
    conv = store.get_or_create(req.conversation_id)
    state = _initial_state(conv.conversation_id, req.message)

    # 1. Diagnosis
    state = await diagnose_node(state)
    yield "step", dict(state["trace"][-1], status="done")

    # 2. Retrieval
    state = await retrieve_node(state)
    yield "step", dict(state["trace"][-1], status="done")

    # 3. Streaming generation
    chunks = []
    async for delta in generate_answer_stream(
        state["diagnosis"],
        state["retrieved_experiences"],
        state["materials"],
        state.get("case_meta") or [],
    ):
        chunks.append(delta)
        yield "token", {"text": delta}

    answer = "".join(chunks)
    state["answer"] = answer
    state["trace"].append({"step": "generate", "detail": {"length": len(answer)}})

    conv.turns.append({"role": "user", "message": req.message, "answer": answer})
    conv.last_diagnosis = state["diagnosis"]

    yield "done", {
        "conversation_id": conv.conversation_id,
        "diagnosis": state["diagnosis"],
        "trace": {"steps": state["trace"], "total_elapsed": None},
        "answer_length": len(answer),
    }
