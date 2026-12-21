"""Lightweight sequential pipeline runner (replaces heavy LangGraph for a 3-step DAG)."""
from app.agent_nodes import diagnose_node, generate_node, retrieve_node
from app.agent_state import AgentState


class _SequentialPipeline:
    async def ainvoke(self, state: AgentState) -> AgentState:
        state = await diagnose_node(state)
        state = await retrieve_node(state)
        state = await generate_node(state)
        return state


def build_graph() -> _SequentialPipeline:
    return _SequentialPipeline()
