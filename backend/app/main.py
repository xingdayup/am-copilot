import json

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from app.database import init_db
from app.ingestion import add_case_from_text
from app.models import ChatRequest, ChatResponse, AddCaseRequest, AddCaseResponse
from app.pipeline import run_chat, run_chat_stream

app = FastAPI(title="AM Copilot")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def startup():
    init_db()


@app.post("/api/chat", response_model=ChatResponse)
async def chat(req: ChatRequest):
    return await run_chat(req)


@app.post("/api/chat/stream")
async def chat_stream(req: ChatRequest):
    async def event_source():
        try:
            async for event, payload in run_chat_stream(req):
                data = json.dumps(payload, ensure_ascii=False)
                yield f"event: {event}\ndata: {data}\n\n"
        except Exception as e:
            data = json.dumps({"message": str(e)}, ensure_ascii=False)
            yield f"event: error\ndata: {data}\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@app.post("/api/add_case", response_model=AddCaseResponse)
async def add_case(req: AddCaseRequest):
    try:
        parsed = await add_case_from_text(req.raw_text)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return AddCaseResponse(case_id=parsed["case_id"], parsed=parsed)
