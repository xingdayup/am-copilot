import asyncio
import json
from typing import Optional

from app.database import get_conn
from app.diagnosis import diagnose
from app.generation import generate_answer
from app.models import ChatRequest, ChatResponse, Diagnosis
from app.retrieval.index import HybridIndex, load_hybrid_index
from app.state import store
from app.tracing import TraceLogger


async def run_chat(req: ChatRequest) -> ChatResponse:
    conv = store.get_or_create(req.conversation_id)
    trace = TraceLogger()

    # 1. Diagnose
    diagnosis = await diagnose(req.message)
    trace.log("diagnosis", diagnosis)

    # 2. Load index and retrieve per problem
    hybrid_index = await load_hybrid_index()
    all_experiences = []
    for problem in diagnosis.get("core_problems", [])[:3]:
        seg_ids = await hybrid_index.search(problem, k=5)
        if not seg_ids:
            continue
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT e.*, s.text, s.segment_title, c.leader FROM experiences e JOIN segments s ON e.segment_id = s.id JOIN cases c ON s.case_id = c.id WHERE e.segment_id IN (%s)" % ",".join("?" * len(seg_ids)),
                seg_ids,
            ).fetchall()
        for r in rows:
            all_experiences.append({
                "problem": r["problem"],
                "insight": r["insight"],
                "source_case_id": r["case_id"],
                "leader": r["leader"],
                "perspective": r["perspective"],
                "evidence_quote": r["evidence_quote"],
            })

    trace.log("retrieval", {"experience_count": len(all_experiences), "problems": diagnosis.get("core_problems", [])})

    # 3. Generate answer
    answer = await generate_answer(diagnosis, all_experiences, [])
    trace.log("answer", {"length": len(answer)})

    conv.turns.append({"role": "user", "message": req.message, "answer": answer})
    conv.last_diagnosis = diagnosis

    return ChatResponse(
        conversation_id=conv.conversation_id,
        answer=answer,
        diagnosis=Diagnosis(**diagnosis),
        trace=trace.to_dict(),
    )
