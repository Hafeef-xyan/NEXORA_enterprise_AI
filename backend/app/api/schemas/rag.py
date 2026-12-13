from typing import Any

from pydantic import BaseModel, Field


class RAGQueryRequest(BaseModel):
    query: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Question to search in the NEXORA knowledge base",
    )



class RAGQueryResponse(BaseModel):
    query: str
    answer: str
    retrieved_count: int
    # Deterministic check of the answer against the retrieved sources
    # (app/guardrails/grounding.py).
    grounding: dict[str, Any]
    sources: list[dict]
