from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(
        ...,
        min_length=1,
        max_length=4000,
        description="The user's question for the NEXORA assistant.",
    )
    conversation_id: str | None = Field(
        default=None,
        max_length=36,
        description="Continue this conversation. Omit to start a new one.",
    )


class DocumentSource(BaseModel):
    """A company document page used for the answer."""

    document_name: str | None
    source_path: str | None
    page_number: int | None
    category: str | None


class ChatResponse(BaseModel):
    conversation_id: str
    # Id of the stored answer message; send feedback against it.
    message_id: str | None = None
    answer: str
    agents: list[str]
    strategy: str
    agent_status: dict[str, str]
    errors: dict[str, str]
    needs_clarification: bool
    sources: list[DocumentSource] = []


class ConversationSummary(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class FeedbackRequest(BaseModel):
    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=1000)


class FeedbackEntry(BaseModel):
    id: int
    rating: str
    comment: str | None
    question: str
    answer: str
    user_id: str
    conversation_id: str
    message_id: str
    created_at: datetime
    updated_at: datetime


class ConversationMessage(BaseModel):
    id: str | None
    role: str
    content: str
