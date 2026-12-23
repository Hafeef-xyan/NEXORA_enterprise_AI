import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sse_starlette.sse import EventSourceResponse

from app.api.deps import get_chat_service, get_current_user
from app.api.rate_limit import chat_limiter, chat_rate_limit
from app.api.schemas.chat import (
    ChatRequest,
    ChatResponse,
    ConversationMessage,
    ConversationRename,
    ConversationSummary,
    FeedbackRequest,
)
from app.auth.context import UserContext
from app.llm.capacity import model_capacity, model_slot
from app.services.chat_service import (
    ApprovalRequiredError,
    ChatService,
    ChatTimeoutError,
    ConversationNotFoundError,
    MessageNotFoundError,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["Chat"])

CONVERSATION_NOT_FOUND = "Conversation not found."


@router.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    user: UserContext = Depends(chat_rate_limit),
    # After the user's own limits: waits for a model slot, or 503 busy.
    _slot: None = Depends(model_slot),
    service: ChatService = Depends(get_chat_service),
):
    """Ask a question and wait for the complete answer.

    503 with code "busy" and Retry-After: too many questions are being
    answered right now (see app/llm/capacity.py)."""

    try:
        return await service.chat(
            user=user,
            message=request.message,
            conversation_id=request.conversation_id,
            approve=request.approve,
        )
    except ConversationNotFoundError:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND) from None
    except ApprovalRequiredError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ChatTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except Exception:
        logger.exception("Chat request failed")
        raise HTTPException(
            status_code=500,
            detail="The request failed. Please try again.",
        ) from None


@router.post("/chat/stream")
async def chat_stream(
    request: ChatRequest,
    user: UserContext = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
):
    """Ask a question and receive progress as Server-Sent Events.

    Refused with 503 "busy" and Retry-After, before the stream opens,
    when too many questions are being answered right now.

    Events: conversation, plan, token, token_reset, agent, answer, error.
    token events carry the answer as it is written; answer carries the
    final text, which replaces the draft.
    Multi-agent answers can take a minute or more on a local model,
    so the client can show which agents are running meanwhile.
    """

    # The rate-limit slot is held until the stream ends (or the client
    # disconnects), not just until this function returns.
    limiter_key = str(user.user_id)
    await chat_limiter.acquire(limiter_key)
    # One of the model slots shared by all users, held like the user's
    # own slot until the stream ends. Waiting for it delays the start of
    # the stream; no slot within the wait is a 503 before it opens.
    try:
        model_turn = await model_capacity.take()
    except BaseException:
        await chat_limiter.release(limiter_key)
        raise

    async def release_slots() -> None:
        model_turn.release()
        await chat_limiter.release(limiter_key)

    stream = service.chat_stream(
        user=user,
        message=request.message,
        conversation_id=request.conversation_id,
        approve=request.approve,
    )

    # Fetch the first event now, so an unknown conversation id is a
    # normal 404 instead of an error inside an open event stream.
    try:
        first_event = await stream.__anext__()
    except ConversationNotFoundError:
        await release_slots()
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND) from None
    except ApprovalRequiredError as exc:
        await release_slots()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except BaseException:
        await release_slots()
        raise

    async def events():
        try:
            event, data = first_event
            yield {"event": event, "data": json.dumps(data, default=str)}

            async for event, data in stream:
                yield {"event": event, "data": json.dumps(data, default=str)}
        finally:
            await stream.aclose()
            await release_slots()

    return EventSourceResponse(events())


@router.get("/conversations", response_model=list[ConversationSummary])
async def list_conversations(
    q: str | None = Query(
        default=None,
        max_length=200,
        description="Only conversations whose title, or a question asked in them, contains this text (case ignored).",
    ),
    user: UserContext = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
):
    """List the caller's conversations, most recent first."""

    return await service.list_conversations(user, q)


@router.patch("/conversations/{conversation_id}", response_model=ConversationSummary)
async def rename_conversation(
    conversation_id: str,
    body: ConversationRename,
    user: UserContext = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
):
    """Rename one of the caller's conversations."""

    try:
        return await service.rename_conversation(user, conversation_id, body.title)
    except ConversationNotFoundError:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND) from None


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=list[ConversationMessage],
)
async def get_conversation_messages(
    conversation_id: str,
    user: UserContext = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
):
    """Return the user and assistant messages of one conversation.

    Assistant answers carry details (agents, their status, sources and
    duration) as the live response showed them; answers saved before
    details were recorded have none.

    While the conversation waits for the user, the last message says
    what for (pending): a clarifying question, or an answer waiting for
    the contact-details choice. That answer is not stored yet: it has no
    id and its contact details are masked."""

    try:
        return await service.get_messages(user, conversation_id)
    except ConversationNotFoundError:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND) from None


@router.post(
    "/conversations/{conversation_id}/messages/{message_id}/feedback",
    status_code=204,
)
async def give_feedback(
    conversation_id: str,
    message_id: str,
    body: FeedbackRequest,
    user: UserContext = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
):
    """Rate an answer (up or down, optional comment). Rating again
    replaces the earlier rating. message_id comes from the chat
    response, the stream's answer event or the messages list."""

    try:
        await service.give_feedback(user, conversation_id, message_id, body.rating, body.comment)
    except ConversationNotFoundError:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND) from None
    except MessageNotFoundError:
        raise HTTPException(
            status_code=404, detail="Answer not found in this conversation."
        ) from None

    return Response(status_code=204)


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str,
    user: UserContext = Depends(get_current_user),
    service: ChatService = Depends(get_chat_service),
):
    """Delete a conversation and its stored messages."""

    try:
        await service.delete_conversation(user, conversation_id)
    except ConversationNotFoundError:
        raise HTTPException(status_code=404, detail=CONVERSATION_NOT_FOUND) from None

    return Response(status_code=204)
