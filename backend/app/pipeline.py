from typing import Optional

from app.agent_state import AgentState
from app.diagnosis import diagnose
from app.generation import generate_answer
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
