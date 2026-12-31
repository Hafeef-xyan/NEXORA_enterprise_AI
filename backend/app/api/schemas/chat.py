from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.api.schemas.rag import DocumentSource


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


class Interrupt(BaseModel):
    """The conversation is paused, waiting for the user.

    clarification: answer the question in the next message.
    confirm_sensitive: reply yes/no (or approve=true/false) to show or
    hide personal contact details in the answer.
    """

    type: Literal["clarification", "confirm_sensitive"]
    message: str


class AnswerGrounding(BaseModel):
    """Whether the answer's figures (and, for documents, its "Source N"
    citations) were found in what it was written from."""

    # "data" (tool results), "documents" (retrieved passages) or "both".
    checked_against: Literal["data", "documents", "both"]
    grounded: bool
    # Figures not found in the data or passages: invented, or
    # calculated from them. Either way, worth checking.
    unsupported_numbers: list[str] = []
    # "Source N" citations that point at no retrieved passage.
    unknown_citations: list[int] = []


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
    # None when nothing was checked (no agent read data or documents).
    grounding: AnswerGrounding | None = None


class ConversationSummary(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime


class ConversationRename(BaseModel):
    title: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="The new title. Spaces at either end are removed.",
    )

    @field_validator("title")
    @classmethod
    def _tidy(cls, value: str) -> str:
        title = " ".join(value.split())
        if not title:
            raise ValueError("The title can't be empty.")
        return title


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
    # The prompt set and models that wrote the answer; None for answers
    # stored before versions were recorded.
    versions: AnswerVersions | None = None
    # The answer's trace in Langfuse; None when it was not traced.
    trace_url: str | None = None


class AnswerVersions(BaseModel):
    """What produced an answer (app.llm.versions). The parts that can be
    None were not recorded before NEXORA 1.1.0."""

    # Hash of the whole prompt set.
    prompts: str
    # Each role's model, as name@digest when the digest is known.
    models: dict[str, str]
    # The NEXORA version.
    app: str | None = None
    # Each role's models that replied: a backup model shows up here.
    used: dict[str, list[str]] | None = None
    search: dict[str, str] | None = None
    settings: dict[str, str | float | bool | None] | None = None


class AnswerDetails(BaseModel):
    """How a stored answer was produced, as the live response showed it."""

    agents: list[str]
    # "single", "parallel" or "sequential"; "clarification" marks a
    # clarifying question the assistant asked instead of answering,
    # "small_talk" a fixed reply to a greeting or thanks, and "denied" a
    # question the user's role does not allow. "none": nothing ran.
    strategy: str
    agent_status: dict[str, str]
    errors: dict[str, str]
    sources: list[DocumentSource] = []
    duration_ms: int | None = None
    # Milliseconds each agent ran. Empty for answers stored before
    # agent times were kept.
    agent_ms: dict[str, int] = {}
    # For an answer that paused for the contact-details choice: what
    # the user chose. None when the answer never asked.
    contact_choice: Literal["shown", "hidden"] | None = None
    # The grounding check, as the live answer showed it. None for
    # answers nothing was checked for, or stored before it existed.
    grounding: AnswerGrounding | None = None


class OwnFeedback(BaseModel):
    rating: Literal["up", "down"]
    comment: str | None = None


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
    # The caller's own rating of this answer, if they gave one.
    feedback: OwnFeedback | None = None
