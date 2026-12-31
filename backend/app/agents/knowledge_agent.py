"""The knowledge agent: answers from company documents (RAG).

The supervisor routes it like the data agents and it returns the same
result shape (domain_results / final_response). It does not use tools:
it is a fixed retrieve -> answer step, which is more reliable with a
small local model than letting it decide when to search.

Access control:
- the graph only runs it for users with knowledge:read;
- retrieval returns only chunks whose required_permission the user
  holds (filtered inside the SQL query);
- each search is written to the audit log with the sources returned.
"""

from typing import Any

from langchain_core.callbacks import adispatch_custom_event
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, StateGraph

from app.agents.domain_agent import user_from_state
from app.agents.state import AgentState
from app.llm.answer_models import SEARCH_EVENT
from app.llm.versions import search_versions
from app.services import audit_service
from app.services.rag_service import RAGService

KNOWLEDGE_DOMAIN = "knowledge"


def _task_text(state: AgentState) -> tuple[str, str]:
    """(search query, question for the answer).

    The search uses the supervisor's focused task. The answer also sees
    anything added to the message, such as earlier agents' results in a
    sequential plan.
    """

    message_text = ""

    for message in reversed(state.get("messages") or []):
        if isinstance(message, HumanMessage):
            message_text = str(message.content)
            break

    task = (state.get("task") or "").strip() or message_text

    return task, message_text or task


def build_knowledge_agent(rag_service: RAGService):
    async def answer(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        query, question = _task_text(state)
        user = user_from_state(state)

        result = await rag_service.aquery(
            query,
            user["permissions"],
            question=question,
            config=config,
        )

        # For the answer's version record: the search models that ran.
        search = search_versions()
        await adispatch_custom_event(
            SEARCH_EVENT,
            {
                name: search[name]
                for name in ("embedding", "reranker")
                if name not in result.get("skipped", ())
            },
            config=config,
        )

        answer_text = result["answer"]
        # Numbers or citations the sources don't back are reported with
        # the answer (grounding), and the screen says to check them.
        grounding = result["grounding"]

        await audit_service.audit_event(
            action="knowledge_search",
            status=audit_service.SUCCESS,
            user=user,
            resource=state.get("conversation_id"),
            detail={
                "query": query,
                "retrieved_count": result["retrieved_count"],
                "grounding": grounding,
                "sources": [
                    f"{source['source_path']}#p{source['page_number']}"
                    for source in result["sources"]
                ],
            },
        )

        return {
            "domain_results": {
                KNOWLEDGE_DOMAIN: {
                    "answer": answer_text,
                    "status": "completed",
                    "sources": result["sources"],
                    "grounded": grounding["grounded"],
                    "grounding": grounding,
                }
            },
            "final_response": answer_text,
        }

    graph = StateGraph(AgentState)
    graph.add_node("answer", answer)
    graph.set_entry_point("answer")
    graph.add_edge("answer", END)

    return graph.compile(name="knowledge_agent")
