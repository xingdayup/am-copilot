from typing import TypedDict, List, Dict, Any, Optional


class AgentState(TypedDict, total=False):
    conversation_id: Optional[str]
    user_message: str
    history: List[Dict[str, Any]]
    diagnosis: Optional[Dict[str, Any]]
    intent: Optional[str]
    core_problems: List[str]
    retrieved_experiences: List[Dict[str, Any]]
    case_meta: List[Dict[str, Any]]
    materials: List[Dict[str, Any]]
    wiki_refs: List[Dict[str, Any]]
    filter_note: str
    boundary_notice: str
    public_section: str
    answer: Optional[str]
    trace: List[Dict[str, Any]]
    budget: int
