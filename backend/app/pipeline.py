import logging
import sys
import time
from typing import List, Dict, Any

from app.agent_nodes import diagnose_node, generate_node, retrieve_node
from app.agent_state import AgentState
from app.config import get_settings
from app.generation import generate_answer_stream
from app.models import ChatRequest, ChatResponse, Diagnosis
from app.state import store
from app.tracing import TraceLogger


logger = logging.getLogger("am_copilot")
if not logger.handlers:
    _handler = logging.StreamHandler(sys.stdout)
    _handler.setFormatter(logging.Formatter("%(asctime)s [AM-Copilot] %(message)s"))
    logger.addHandler(_handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def _log_turn(state: AgentState, elapsed: float) -> None:
    steps = {s["step"]: s.get("detail", {}) for s in state.get("trace", [])}
    diag = steps.get("diagnose", {})
    ret = steps.get("retrieve", {})
    gen = steps.get("generate", {})
    tools = [c.get("tool") for c in ret.get("calls", []) if isinstance(c, dict) and c.get("tool")]
    cfg = get_settings()
    model = cfg.chat_gateway.model if cfg.online else "offline"
    logger.info(
        "intent=%s planner=%s stop=%s tools=%s dense_degraded=%s mode=%s coaching=%s model=%s dropped_tips=%s reason=%s elapsed=%.2fs",
        state.get("intent"),
        diag.get("planner", "rules"),
        ret.get("stop", ""),
        tools,
        ret.get("degraded_bm25", False),
        gen.get("mode", ""),
        gen.get("coaching", ""),
        model,
        gen.get("dropped_tips", 0),
        gen.get("reason", ""),
        elapsed,
    )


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
        wiki_refs=[],
        filter_note="",
        boundary_notice="",
        answer=None,
        trace=[],
        budget=4,
    )


def _record_turn(conv, req_message: str, state: AgentState, answer: str, elapsed: float) -> None:
    conv.turns.append({
        "role": "user",
        "message": req_message,
        "query": state["diagnosis"].get("query", req_message),
        "intent": state["intent"],
        "hard_filters": dict(state["diagnosis"].get("hard_filters") or {}),
        "answer": answer,
        "clarify": state["intent"] == "vague",
    })
    conv.last_diagnosis = state["diagnosis"]
    _log_turn(state, elapsed)


async def run_chat(req: ChatRequest) -> ChatResponse:
    t0 = time.perf_counter()
    conv = store.get_or_create(req.conversation_id)
    trace_logger = TraceLogger()
    state = _initial_state(conv.conversation_id, req.message, conv.turns[-3:])

    state = await diagnose_node(state)
    state = await retrieve_node(state)
    state = await generate_node(state)

    elapsed = round(time.perf_counter() - t0, 2)
    _record_turn(conv, req.message, state, state["answer"], elapsed)

    for step in state["trace"]:
        trace_logger.log(step["step"], step["detail"])

    return ChatResponse(
        conversation_id=conv.conversation_id,
        answer=state["answer"],
        diagnosis=Diagnosis(**{
            "intent": state["intent"],
            "core_problems": state["diagnosis"].get("core_problems", []),
            "strengths": state["diagnosis"].get("strengths", []),
            "hard_filters": state["diagnosis"].get("hard_filters", {}),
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
    public_wiki_refs = [
        {k: v for k, v in w.items() if k != "prompt_digest"}
        for w in (state.get("wiki_refs") or [])
    ]
    yield "step", {
        **state["trace"][-1],
        "status": "done",
        "case_meta": state.get("case_meta") or [],
        "materials": state.get("materials") or [],
        "wiki_refs": public_wiki_refs,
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
        wiki_refs=state.get("wiki_refs") or [],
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
    _record_turn(conv, req.message, state, answer, elapsed)

    yield "done", {
        "conversation_id": conv.conversation_id,
        "diagnosis": state["diagnosis"],
        "case_meta": state.get("case_meta") or [],
        "materials": state.get("materials") or [],
        "wiki_refs": public_wiki_refs,
        "filter_note": state.get("filter_note") or "",
        "boundary_notice": state.get("boundary_notice") or "",
        "clarify_card": audit.get("clarify_card"),
        "trace": {"steps": state["trace"], "total_elapsed": elapsed},
        "answer_length": len(answer),
    }
