from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import init_db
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


@app.post("/api/add_case")
async def add_case(req: AddCaseRequest):
    # TODO: implement single-case ingestion
    return {"case_id": "", "parsed": {}}
