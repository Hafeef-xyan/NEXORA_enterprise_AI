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
    approve: bool | None = Field(
        default=None,
        description=(
            "Answer to a confirm_sensitive interrupt: show (true) or hide "
            "(false) personal contact details. A plain yes/no message works too."
        ),
    )


class DocumentSource(BaseModel):
    """A company document page used for the answer."""

    document_name: str | None
    source_path: str | None
    page_number: int | None
    category: str | None


class Interrupt(BaseModel):
    """The conversation is paused, waiting for the user.

    clarification: answer the question in the next message.
    confirm_sensitive: reply yes/no (or approve=true/false) to show or
    hide personal contact details in the answer.
    """

    type: Literal["clarification", "confirm_sensitive"]
    message: str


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
    interrupt: Interrupt | None = None
    sources: list[DocumentSource] = []
    # How long the turn took, from the request to the final answer.
    duration_ms: int | None = None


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


class AnswerDetails(BaseModel):
    """How a stored answer was produced, as the live response showed it."""

    agents: list[str]
    strategy: str
    agent_status: dict[str, str]
    errors: dict[str, str]
    sources: list[DocumentSource] = []
    duration_ms: int | None = None


class ConversationMessage(BaseModel):
    id: str | None
    role: str
    content: str
    # Set on assistant answers. None for questions, clarifying
    # questions, and answers saved before details were recorded.
    details: AnswerDetails | None = None
    # Set on the last message while the conversation waits for the user:
    # the clarifying question (answer it in the next message), or an
    # answer waiting for the contact-details choice. That answer is not
    # stored yet, so it has no id and shows contact details masked.
    pending: Interrupt | None = None
