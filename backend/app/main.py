from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.database import init_db
from app.ingestion import add_case_from_text
from app.models import ChatRequest, ChatResponse, AddCaseRequest, AddCaseResponse
from app.pipeline import run_chat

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


@app.post("/api/add_case", response_model=AddCaseResponse)
async def add_case(req: AddCaseRequest):
    try:
        parsed = await add_case_from_text(req.raw_text)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return AddCaseResponse(case_id=parsed["case_id"], parsed=parsed)
