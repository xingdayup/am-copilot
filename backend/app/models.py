from pydantic import BaseModel
from typing import List, Optional, Dict, Any


class Diagnosis(BaseModel):
    intent: str = "advise"
    core_problems: List[str]
    strengths: List[str]
    hard_filters: Dict[str, Any]


class Experience(BaseModel):
    problem: str
    insight: str
    source_case_id: str
    leader: str
    perspective: str
    evidence_quote: str


class ChatRequest(BaseModel):
    conversation_id: Optional[str] = None
    message: str


class ChatResponse(BaseModel):
    conversation_id: str
    answer: str
    diagnosis: Diagnosis
    trace: Dict[str, Any]


class AddCaseRequest(BaseModel):
    raw_text: str
    media_token: Optional[str] = None


class AddCaseResponse(BaseModel):
    case_id: str
    parsed: Dict[str, Any]


class WikiCompileRequest(BaseModel):
    page_id: Optional[str] = None
    force: bool = False
    use_llm: bool = True
