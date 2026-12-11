import json
from typing import TypedDict, List, Dict, Any, Optional


class AgentState(TypedDict):
    conversation_id: Optional[str]
    user_message: str
    diagnosis: Optional[Dict[str, Any]]
    intent: Optional[str]
    core_problems: List[str]
    retrieved_experiences: List[Dict[str, Any]]
    case_meta: List[Dict[str, Any]]
    materials: List[Dict[str, Any]]
    answer: Optional[str]
    trace: List[Dict[str, Any]]
    budget: int
