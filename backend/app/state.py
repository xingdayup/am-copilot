import json
import uuid
from dataclasses import dataclass, field
from typing import Dict, Any, Optional, List


@dataclass
class Conversation:
    conversation_id: str
    turns: List[Dict[str, Any]] = field(default_factory=list)
    last_diagnosis: Optional[Dict] = None
    read_cases: List[str] = field(default_factory=list)


class ConversationStore:
    def __init__(self):
        self._store: Dict[str, Conversation] = {}

    def get_or_create(self, cid: Optional[str]) -> Conversation:
        if not cid or cid not in self._store:
            cid = cid or str(uuid.uuid4())
            self._store[cid] = Conversation(conversation_id=cid)
        return self._store[cid]


store = ConversationStore()
