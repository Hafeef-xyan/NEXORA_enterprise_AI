"""Chat on top of the supervisor graph, plus conversation management.

Each conversation is one LangGraph thread: its id is the thread_id, its
messages live in the checkpointer (Postgres), and the app_conversations
table records who owns it so users only see their own conversations.
"""

import asyncio
import logging
import time
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langgraph.types import Command
from sqlalchemy import exists, or_, select

from app.agents.errors import public_agent_error
from app.agents.supervisor import SYNTHESIS_TAG
from app.auth.context import UserContext
from app.auth.rbac import PII_READ
from app.core.config import settings
from app.core.logging import current_request_id
from app.core.metrics import (
    AGENT_RUNS,
    ANSWER_FEEDBACK,
    ANSWER_GROUNDING,
    CHAT_CLARIFICATIONS,
    CHAT_DURATION,
    CHAT_TURNS,
    GUARDRAIL_TRIGGERS,
)
from app.core.tracing import callbacks_for, score_trace, trace_id_for
from app.database.connection import SessionLocal
from app.database.models import AnswerDetails, AuditLog, ChatFeedback, Conversation
from app.guardrails.grounding import check_figures
from app.guardrails.injection import injection_signals
from app.guardrails.output import StreamMasker, mask_sensitive
from app.llm.answer_models import AnswerModels
from app.llm.versions import answer_versions, merge_used, trace_versions
from app.orchestration.supervisor_graph import (
    AGENT_TAG_PREFIX,
    CLARIFICATION,
    CONFIRM_SENSITIVE,
)
from app.services import audit_service, feedback_service

logger = logging.getLogger(__name__)

TITLE_MAX_CHARS = 80
GRAPH_RECURSION_LIMIT = 50

# The answer says the user's role does not allow the question.
DENIED_STRATEGY = "denied"


class ConversationNotFoundError(LookupError):
    """The conversation does not exist or belongs to another user."""


class MessageNotFoundError(LookupError):
    """No assistant answer with that id in the conversation."""


class ApprovalRequiredError(ValueError):
    """The conversation waits for a yes/no and the message was neither."""


YES = {"yes", "y", "ok", "okay", "show", "show them", "approve", "sure"}
NO = {"no", "n", "hide", "don't", "dont", "do not", "cancel"}


def _parse_yes_no(message: str) -> bool | None:
    text = message.strip().lower().rstrip(".!")
    if text in YES:
        return True
    if text in NO:
        return False
    return None


class ChatTimeoutError(TimeoutError):
    """The whole chat request took longer than allowed."""


def _answer_grounding(state: dict[str, Any], answer: str) -> dict[str, Any] | None:
    """The grounding of the final answer, from each agent's own check.

    One agent: its check is the answer's. Several: the combined answer's
    figures are checked against the agents' answers, and a figure an
    agent couldn't back is reported if the combined answer repeats it.
    None when no agent read data or documents.
    """

    results = state.get("domain_results") or {}
    agents = [agent for agent in state.get("active_agents") or [] if agent in results]
    checks = {
        agent: results[agent]["grounding"]
        for agent in agents
        if isinstance(results[agent], dict) and results[agent].get("grounding")
    }
    if not checks:
        return None

    kinds = {"documents" if agent == "knowledge" else "data" for agent in checks}
    unsupported: set[str] = set()
    unknown: set[int] = set()

    if len(agents) == 1:
        check = next(iter(checks.values()))
        unsupported.update(check.get("unsupported_numbers") or [])
        unknown.update(check.get("unknown_citations") or [])
    else:
        question = next(
            (
                str(message.content)
                for message in reversed(state.get("messages") or [])
                if isinstance(message, HumanMessage)
            ),
            "",
        )
        combined = check_figures(
            answer, [str(results[agent].get("answer") or "") for agent in agents], question
        )
        unsupported.update(combined.unsupported_numbers)
        for check in checks.values():
            unsupported.update(
                number for number in check.get("unsupported_numbers") or [] if number in answer
            )

    return {
        "checked_against": "both" if len(kinds) == 2 else kinds.pop(),
        "grounded": not unsupported and not unknown,
        "unsupported_numbers": sorted(unsupported),
        "unknown_citations": sorted(unknown),
    }


def _summary(row: Conversation) -> dict[str, Any]:
    return {
        "id": row.id,
        "title": row.title,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
    }


def _like_escape(text: str) -> str:
    """Match % and _ literally in an ILIKE pattern."""

    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _make_title(message: str) -> str:
    title = " ".join(message.split())

    if len(title) > TITLE_MAX_CHARS:
        title = title[: TITLE_MAX_CHARS - 3].rstrip() + "..."

    return title or "New conversation"


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _answer_strategy(state: dict[str, Any]) -> str:
    """How the answer was made: the plan's strategy, or DENIED_STRATEGY
    when the user's role allowed none of the agents it needed."""

    strategy = str((state.get("execution_plan") or {}).get("strategy") or "none")
    if strategy == "none" and state.get("access_denied"):
        return DENIED_STRATEGY
    return strategy


def _summarize_turn(
    conversation_id: str,
    state: dict[str, Any],
    pending: dict[str, Any] | None = None,
    duration_ms: int | None = None,
) -> dict[str, Any]:
    """The public result of one chat turn, taken from the final graph state.

    pending: the interrupt the graph is paused on, if any. While an
    answer waits for confirmation it is shown with contact details
    masked (the preview), never the raw text from the state.
    """

    knowledge = (state.get("domain_results") or {}).get("knowledge") or {}
    messages = state.get("messages") or []
    last = messages[-1] if messages else None

    return {
        "conversation_id": conversation_id,
        # The stored answer message: the target for feedback.
        "message_id": (last.id if isinstance(last, AIMessage) and not pending else None),
        "answer": (
            pending.get("preview", pending.get("message", ""))
            if pending
            else state.get("final_response") or ""
        ),
        "agents": list(state.get("active_agents") or []),
        "strategy": _answer_strategy(state),
        "agent_status": dict(state.get("agent_status") or {}),
        "errors": {
            agent: public_agent_error(str(error))
            for agent, error in (state.get("errors") or {}).items()
        },
        "needs_clarification": bool(pending and pending["type"] == CLARIFICATION),
        # What the paused conversation waits for: the next message on
        # this conversation answers it.
        "interrupt": (
            {"type": pending["type"], "message": pending.get("message", "")} if pending else None
        ),
        # Documents behind the knowledge agent's part of the answer.
        "sources": list(knowledge.get("sources") or []),
        "duration_ms": duration_ms,
        "agent_ms": dict(state.get("agent_ms") or {}),
        "grounding": (
            None
            if pending and pending["type"] == CLARIFICATION
            else _answer_grounding(state, state.get("final_response") or "")
        ),
        # Set by _finish_turn on the answer that follows the choice.
        "contact_choice": None,
    }


# The parts of a turn summary stored with the answer (AnswerDetails).
DETAIL_FIELDS = (
    "agents",
    "strategy",
    "agent_status",
    "errors",
    "sources",
    "duration_ms",
    "agent_ms",
    "contact_choice",
    "grounding",
)

CLARIFICATION_STRATEGY = "clarification"


def _detail_values(row: AnswerDetails) -> dict[str, Any]:
    values = {field: getattr(row, field) for field in DETAIL_FIELDS}
    # Rows stored before migration 0009 have no agent times.
    values["agent_ms"] = values["agent_ms"] or {}
    return values


def _turn_trace_id() -> str | None:
    """The Langfuse trace of this request's chat turn: derived from the
    request ID, so the run config and the stored answer agree on it.
    None when tracing is off or outside a request."""

    request_id = current_request_id()
    return trace_id_for(request_id) if request_id else None


def _grounding_result(grounding: dict[str, Any] | None) -> str:
    if grounding is None:
        return "unchecked"
    return "grounded" if grounding.get("grounded") else "flagged"


def _elapsed_ms(started: float) -> int:
    return round((time.monotonic() - started) * 1000)


def _interrupt_of(snapshot: Any) -> dict[str, Any] | None:
    """What a paused conversation waits for, from its graph state."""

    interrupts = getattr(snapshot, "interrupts", None) or ()
    return dict(interrupts[0].value) if interrupts else None


class ChatService:
    def __init__(self, graph: Any, checkpointer: Any):
        self.graph = graph
        self.checkpointer = checkpointer

    # ---- Conversations (sync DB work runs in a thread) -----------------

    def _get_or_create_sync(
        self,
        user: UserContext,
        conversation_id: str | None,
        first_message: str,
    ) -> str:
        with SessionLocal() as db:
            if conversation_id:
                conversation = db.get(Conversation, conversation_id)

                if conversation is None or conversation.user_id != user.user_id:
                    raise ConversationNotFoundError(conversation_id)

                return conversation.id

            conversation = Conversation(
                user_id=user.user_id,
                title=_make_title(first_message),
            )
            db.add(conversation)
            db.commit()

            return conversation.id

    def _touch_sync(self, conversation_id: str) -> None:
        with SessionLocal() as db:
            conversation = db.get(Conversation, conversation_id)

            if conversation is not None:
                conversation.updated_at = _utcnow()
                db.commit()

    def _paused_ms_sync(self, conversation_id: str) -> int | None:
        with SessionLocal() as db:
            conversation = db.get(Conversation, conversation_id)
            return conversation.paused_ms if conversation is not None else None

    def _paused_versions_sync(self, conversation_id: str) -> dict[str, Any] | None:
        with SessionLocal() as db:
            conversation = db.get(Conversation, conversation_id)
            return conversation.paused_versions if conversation is not None else None

    def _set_paused_sync(
        self, conversation_id: str, paused_ms: int | None, versions: dict[str, Any] | None
    ) -> None:
        with SessionLocal() as db:
            conversation = db.get(Conversation, conversation_id)

            if conversation is not None and (
                conversation.paused_ms != paused_ms or conversation.paused_versions != versions
            ):
                conversation.paused_ms = paused_ms
                conversation.paused_versions = versions
                db.commit()

    def _list_sync(self, user: UserContext, query: str | None = None) -> list[dict[str, Any]]:
        statement = (
            select(Conversation)
            .where(Conversation.user_id == user.user_id)
            .order_by(Conversation.updated_at.desc())
        )

        if query:
            # Words in the title, or in any question asked in it. The
            # questions are in the audit log's chat events (the
            # checkpoints aren't searchable), written by this user only.
            pattern = f"%{_like_escape(query)}%"
            asked = exists().where(
                AuditLog.action == "chat",
                AuditLog.user_id == str(user.user_id),
                AuditLog.resource == Conversation.id,
                AuditLog.detail["question"].astext.ilike(pattern, escape="\\"),
            )
            statement = statement.where(or_(Conversation.title.ilike(pattern, escape="\\"), asked))

        with SessionLocal() as db:
            rows = db.scalars(statement).all()
            return [_summary(row) for row in rows]

    def _rename_sync(self, user: UserContext, conversation_id: str, title: str) -> dict[str, Any]:
        with SessionLocal() as db:
            conversation = db.get(Conversation, conversation_id)
            if conversation is None or conversation.user_id != user.user_id:
                raise ConversationNotFoundError(conversation_id)
            # The list stays in the order of the last question asked.
            conversation.title = title
            db.commit()
            return _summary(conversation)

    def _require_owned_sync(
        self,
        user: UserContext,
        conversation_id: str,
    ) -> Conversation:
        with SessionLocal() as db:
            conversation = db.get(Conversation, conversation_id)

            if conversation is None or conversation.user_id != user.user_id:
                raise ConversationNotFoundError(conversation_id)

            db.expunge(conversation)
            return conversation

    def _delete_row_sync(self, conversation_id: str) -> None:
        with SessionLocal() as db:
            conversation = db.get(Conversation, conversation_id)

            if conversation is not None:
                db.delete(conversation)
                db.commit()

    def _save_details_sync(self, summary: dict[str, Any], versions: dict[str, Any]) -> None:
        with SessionLocal() as db:
            db.merge(
                AnswerDetails(
                    message_id=summary["message_id"],
                    conversation_id=summary["conversation_id"],
                    trace_id=_turn_trace_id(),
                    versions=versions,
                    **{field: summary[field] for field in DETAIL_FIELDS},
                )
            )
            db.commit()

    def _details_sync(self, conversation_id: str) -> dict[str, dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(
                select(AnswerDetails).where(AnswerDetails.conversation_id == conversation_id)
            ).all()

            return {row.message_id: _detail_values(row) for row in rows}

    def _own_feedback_sync(
        self, user: UserContext, conversation_id: str
    ) -> dict[str, dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(
                select(ChatFeedback).where(
                    ChatFeedback.conversation_id == conversation_id,
                    ChatFeedback.user_id == str(user.user_id),
                )
            ).all()

            return {
                row.message_id: {
                    "rating": "up" if row.rating > 0 else "down",
                    "comment": row.comment,
                }
                for row in rows
            }

    async def _save_details(self, summary: dict[str, Any], versions: dict[str, Any]) -> None:
        """Keep how a finished answer was produced, for reopening it.

        Only finished answers have a message id (a paused turn has
        none). The answer itself is already stored, so a failure here
        is logged and the turn still succeeds.
        """

        if not summary.get("message_id"):
            return
        if summary.get("strategy") != CLARIFICATION_STRATEGY:
            grounding = summary.get("grounding")
            ANSWER_GROUNDING.labels(result=_grounding_result(grounding)).inc()
            trace_id = _turn_trace_id()
            if trace_id and grounding is not None:
                # 1 when every figure and citation is backed, else 0.
                score_trace(
                    trace_id,
                    "grounded",
                    1.0 if grounding.get("grounded") else 0.0,
                    score_id=f"grounding-{summary['message_id']}",
                )
        try:
            await asyncio.to_thread(self._save_details_sync, summary, versions)
        except Exception:
            logger.exception("Could not save answer details for %s", summary["conversation_id"])

    async def _remember_pause(self, summary: dict[str, Any], versions: dict[str, Any]) -> None:
        """Keep how long an answer took, and what wrote it, before it
        paused for a contact-details choice, so the resumed answer reports
        the whole of it; clear both once nothing waits.

        A clarifying question is its own turn (the reply starts the
        next one), so its time is not carried over.
        """

        interrupt = summary.get("interrupt") or {}
        paused = interrupt.get("type") == CONFIRM_SENSITIVE
        try:
            await asyncio.to_thread(
                self._set_paused_sync,
                summary["conversation_id"],
                summary.get("duration_ms") if paused else None,
                versions if paused else None,
            )
        except Exception:
            logger.exception("Could not record the paused time for %s", summary["conversation_id"])

    async def _finish_turn(
        self,
        conversation_id: str,
        state: dict[str, Any],
        started: float,
        earlier_ms: int,
        contact_choice: str | None,
        models: AnswerModels,
    ) -> dict[str, Any]:
        """The turn summary, with its time and details recorded."""

        pending = await self._pending_interrupt(conversation_id)
        summary = _summarize_turn(
            conversation_id,
            state,
            pending,
            duration_ms=earlier_ms + _elapsed_ms(started),
        )
        if summary["message_id"]:
            summary["contact_choice"] = contact_choice
        versions = answer_versions(models.used)
        if contact_choice is not None:
            # This finishes an answer that was written before the choice.
            versions = merge_used(
                versions, await asyncio.to_thread(self._paused_versions_sync, conversation_id)
            )
        await self._remember_pause(summary, versions)
        await self._save_details(summary, versions)
        if pending is not None and pending["type"] == CLARIFICATION:
            CHAT_CLARIFICATIONS.inc()
            await self._mark_clarification(conversation_id, state, summary, versions)
        return summary

    async def _mark_clarification(
        self,
        conversation_id: str,
        state: dict[str, Any],
        summary: dict[str, Any],
        versions: dict[str, Any],
    ) -> None:
        """Store details for a clarifying question, so it still reads
        as a question once the user has answered it and the
        conversation is reopened. The question is the last stored
        message."""

        messages = state.get("messages") or []
        last = messages[-1] if messages else None
        if not isinstance(last, AIMessage) or not last.id:
            return
        await self._save_details(
            {
                **summary,
                "message_id": last.id,
                "conversation_id": conversation_id,
                "strategy": CLARIFICATION_STRATEGY,
                "agents": [],
                "agent_status": {},
                "errors": {},
                "sources": [],
                "agent_ms": {},
                "grounding": None,
                "contact_choice": None,
            },
            versions,
        )

    async def list_conversations(
        self, user: UserContext, query: str | None = None
    ) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_sync, user, (query or "").strip() or None)

    async def rename_conversation(
        self, user: UserContext, conversation_id: str, title: str
    ) -> dict[str, Any]:
        summary = await asyncio.to_thread(self._rename_sync, user, conversation_id, title)
        await audit_service.audit_event(
            action="conversation_rename",
            status=audit_service.SUCCESS,
            user=user,
            resource=conversation_id,
            detail={"title": title},
        )
        return summary

    async def get_messages(
        self,
        user: UserContext,
        conversation_id: str,
    ) -> list[dict[str, Any]]:
        await asyncio.to_thread(self._require_owned_sync, user, conversation_id)

        snapshot = await self.graph.aget_state(self._config(conversation_id))
        values = snapshot.values or {}
        messages = values.get("messages", [])
        details = await asyncio.to_thread(self._details_sync, conversation_id)
        feedback = await asyncio.to_thread(self._own_feedback_sync, user, conversation_id)
        pending = _interrupt_of(snapshot)

        result = []
        for message in messages:
            if isinstance(message, HumanMessage):
                role = "user"
            elif isinstance(message, AIMessage) and not message.tool_calls:
                role = "assistant"
            else:
                continue

            content = message.content
            if not isinstance(content, str):
                content = str(content)

            result.append(
                {
                    "id": message.id,
                    "role": role,
                    "content": content,
                    "details": details.get(message.id) if role == "assistant" else None,
                    "pending": None,
                    "feedback": feedback.get(message.id) if role == "assistant" else None,
                }
            )

        if pending is None:
            return result

        interrupt = {"type": pending["type"], "message": pending.get("message", "")}

        if pending["type"] == CONFIRM_SENSITIVE:
            # The answer is not stored until the user chooses: show the
            # preview the live turn showed (contact details masked for
            # everyone) with how it was produced.
            summary = _summarize_turn(
                conversation_id,
                values,
                pending,
                duration_ms=await asyncio.to_thread(self._paused_ms_sync, conversation_id),
            )
            result.append(
                {
                    "id": None,
                    "role": "assistant",
                    "content": summary["answer"],
                    "details": {field: summary[field] for field in DETAIL_FIELDS},
                    "pending": interrupt,
                }
            )
        elif result and result[-1]["role"] == "assistant":
            # Clarification: the question is the last stored message.
            result[-1]["pending"] = interrupt

        return result

    async def give_feedback(
        self,
        user: UserContext,
        conversation_id: str,
        message_id: str,
        rating: str,
        comment: str | None = None,
    ) -> None:
        """Rate one answer in the caller's own conversation."""

        messages = await self.get_messages(user, conversation_id)

        for index, message in enumerate(messages):
            if message["id"] == message_id and message["role"] == "assistant":
                question = next(
                    (
                        earlier["content"]
                        for earlier in reversed(messages[:index])
                        if earlier["role"] == "user"
                    ),
                    "",
                )
                break
        else:
            raise MessageNotFoundError(message_id)

        await asyncio.to_thread(
            feedback_service.save_feedback,
            user_id=str(user.user_id),
            conversation_id=conversation_id,
            message_id=message_id,
            rating=rating,
            comment=comment,
            question=question,
            answer=message["content"],
        )
        ANSWER_FEEDBACK.labels(rating=rating).inc()
        # The rating also scores the answer's trace (1 helpful, 0 not),
        # so Langfuse can compare prompt and model versions by it.
        trace_id = await asyncio.to_thread(feedback_service.answer_trace_id, message_id)
        if trace_id:
            score_trace(
                trace_id,
                "user_feedback",
                1.0 if rating == "up" else 0.0,
                comment,
                # One score per user and answer: rating again replaces it.
                score_id=f"feedback-{message_id}-{user.user_id}",
            )
        await audit_service.audit_event(
            action="feedback",
            status=audit_service.SUCCESS,
            user=user,
            resource=conversation_id,
            detail={"message_id": message_id, "rating": rating},
        )

    async def delete_conversation(
        self,
        user: UserContext,
        conversation_id: str,
    ) -> None:
        await asyncio.to_thread(self._require_owned_sync, user, conversation_id)
        await self.checkpointer.adelete_thread(conversation_id)
        await asyncio.to_thread(self._delete_row_sync, conversation_id)
        await audit_service.audit_event(
            action="conversation_delete",
            status=audit_service.SUCCESS,
            user=user,
            resource=conversation_id,
        )

    # ---- Chat ------------------------------------------------------------

    @staticmethod
    def _config(
        conversation_id: str,
        user: UserContext | None = None,
        models: AnswerModels | None = None,
    ) -> dict[str, Any]:
        config: dict[str, Any] = {
            "recursion_limit": GRAPH_RECURSION_LIMIT,
            "configurable": {"thread_id": conversation_id},
        }
        callbacks: list[Any] = [models] if models is not None else []

        if user is not None:
            # Shown on the Langfuse trace when tracing is on
            # (app.core.tracing), so one turn can be found by user,
            # conversation (the Langfuse session) or the request ID from
            # the logs, and compared across prompt and model versions.
            tags = ["chat", f"role:{user.role}"]
            config["run_name"] = "nexora_chat_turn"
            config["tags"] = tags
            config["metadata"] = {
                "conversation_id": conversation_id,
                "user_id": str(user.user_id),
                "role": user.role,
                "request_id": current_request_id(),
                **trace_versions(),
                "langfuse_session_id": conversation_id,
                "langfuse_user_id": str(user.user_id),
                "langfuse_tags": tags,
            }
            callbacks += callbacks_for(_turn_trace_id())

        if callbacks:
            config["callbacks"] = callbacks
        return config

    @staticmethod
    def _graph_input(
        user: UserContext,
        message: str,
        conversation_id: str,
    ) -> dict[str, Any]:
        return {
            "messages": [HumanMessage(content=message)],
            # Trusted identity from the verified token. Set on every
            # turn, so a role change applies from the next message.
            "user_id": user.user_id,
            "username": user.username,
            "role": user.role,
            "permissions": sorted(user.permissions),
            "access_level": user.access_level,
            "branch_scope": user.branch_scope.to_claim(),
            "conversation_id": conversation_id,
        }

    async def _pending_interrupt(self, conversation_id: str) -> dict[str, Any] | None:
        snapshot = await self.graph.aget_state(self._config(conversation_id))
        return _interrupt_of(snapshot)

    async def _turn_input(
        self,
        user: UserContext,
        message: str,
        conversation_id: str,
        approve: bool | None,
    ) -> tuple[Any, int, str | None]:
        """A new turn, or the resume of a paused one (LangGraph Command).

        Also returns the time already spent on the answer (a resumed
        contact-details choice finishes an answer that ran before) and
        that choice: "shown", "hidden", or None when nothing was asked.
        """

        pending = await self._pending_interrupt(conversation_id)
        fresh = self._graph_input(user, message, conversation_id)

        if pending is None:
            return fresh, 0, None

        # Identity is refreshed on resume too (a role may have changed).
        identity = {key: value for key, value in fresh.items() if key != "messages"}

        if pending["type"] == CONFIRM_SENSITIVE:
            decision = approve if approve is not None else _parse_yes_no(message)
            if decision is None:
                raise ApprovalRequiredError(pending.get("message", ""))
            await audit_service.audit_event(
                action="sensitive_data_confirmation",
                status=audit_service.SUCCESS,
                user=user,
                resource=conversation_id,
                detail={"approved": decision},
            )
            earlier_ms = await asyncio.to_thread(self._paused_ms_sync, conversation_id)
            choice = "shown" if decision else "hidden"
            return Command(resume=decision, update=identity), earlier_ms or 0, choice

        # Clarification: the message is the user's answer.
        return Command(resume=message, update=identity), 0, None

    @staticmethod
    async def _flag_injection(
        user: UserContext,
        conversation_id: str,
        message: str,
    ) -> None:
        """Audit questions that look like prompt injection (not blocked)."""

        signals = injection_signals(message)
        if signals:
            GUARDRAIL_TRIGGERS.labels(guardrail="prompt_injection").inc()
            logger.warning("Possible prompt injection in %s", conversation_id)
            await audit_service.audit_event(
                action="prompt_injection_suspected",
                status=audit_service.FLAGGED,
                user=user,
                resource=conversation_id,
                detail={"question": message, "signals": signals},
            )

    @staticmethod
    async def _audit_turn(
        user: UserContext,
        conversation_id: str,
        message: str,
        started: float,
        state: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        """One audit row per chat turn, plus one per denied domain set."""

        state = state or {}
        plan = state.get("execution_plan") or {}
        denied = list(state.get("access_denied") or [])

        if error:
            status = audit_service.FAILURE
        elif denied and plan.get("strategy", "none") == "none":
            status = audit_service.DENIED
        else:
            status = audit_service.SUCCESS

        strategy = str(plan.get("strategy") or "none")
        outcome = "timeout" if error == "timeout" else "error" if error else status
        CHAT_TURNS.labels("ok" if outcome == audit_service.SUCCESS else outcome).inc()
        CHAT_DURATION.labels(strategy).observe(time.monotonic() - started)
        for agent, agent_status in dict(state.get("agent_status") or {}).items():
            AGENT_RUNS.labels(str(agent), str(agent_status)).inc()

        await audit_service.audit_event(
            action="chat",
            status=status,
            user=user,
            resource=conversation_id,
            detail={
                "question": message,
                "agents": list(state.get("active_agents") or []),
                "strategy": plan.get("strategy", "none"),
                "access_denied": denied,
                "agent_status": dict(state.get("agent_status") or {}),
                "error": error,
                "duration_ms": _elapsed_ms(started),
            },
        )

        if denied:
            await audit_service.audit_event(
                action="access_denied",
                status=audit_service.DENIED,
                user=user,
                resource=conversation_id,
                detail={"domains": denied, "question": message},
            )

    async def chat(
        self,
        user: UserContext,
        message: str,
        conversation_id: str | None = None,
        approve: bool | None = None,
    ) -> dict[str, Any]:
        """Run one chat turn and return the final answer."""

        conversation_id = await asyncio.to_thread(
            self._get_or_create_sync,
            user,
            conversation_id,
            message,
        )
        await self._flag_injection(user, conversation_id, message)

        started = time.monotonic()
        models = AnswerModels()
        turn_input, earlier_ms, contact_choice = await self._turn_input(
            user, message, conversation_id, approve
        )

        try:
            state = await asyncio.wait_for(
                self.graph.ainvoke(
                    turn_input,
                    config=self._config(conversation_id, user, models),
                ),
                timeout=settings.CHAT_REQUEST_TIMEOUT_SECONDS,
            )
        except TimeoutError as exc:
            await self._audit_turn(user, conversation_id, message, started, error="timeout")
            raise ChatTimeoutError(
                "The request did not finish within "
                f"{settings.CHAT_REQUEST_TIMEOUT_SECONDS:.0f} seconds."
            ) from exc
        except Exception as exc:
            await self._audit_turn(
                user,
                conversation_id,
                message,
                started,
                error=type(exc).__name__,
            )
            raise
        finally:
            await asyncio.to_thread(self._touch_sync, conversation_id)

        await self._audit_turn(user, conversation_id, message, started, state)
        return await self._finish_turn(
            conversation_id, state, started, earlier_ms, contact_choice, models
        )

    async def chat_stream(
        self,
        user: UserContext,
        message: str,
        conversation_id: str | None = None,
        approve: bool | None = None,
    ) -> AsyncGenerator[tuple[str, dict[str, Any]]]:
        """Run one chat turn and yield (event, data) progress events.

        Events, in order:
          conversation  - the conversation id (new or existing)
          plan          - which agents will run and how
          token         - the next piece of the answer as it is written
          token_reset   - discard the token text so far (see below)
          agent         - one agent finished or failed
          answer        - the final answer and turn summary
          error         - the turn failed (last event)

        Tokens are a live draft. token_reset means the text so far was
        not the answer after all (the model went on to call a tool, or a
        fallback model started again). The answer event always carries
        the complete, final text: clients should replace the draft with
        it (it may add notes, such as which data the user cannot see).
        """

        conversation_id = await asyncio.to_thread(
            self._get_or_create_sync,
            user,
            conversation_id,
            message,
        )
        await self._flag_injection(user, conversation_id, message)

        turn_input, earlier_ms, contact_choice = await self._turn_input(
            user, message, conversation_id, approve
        )

        yield "conversation", {"conversation_id": conversation_id}

        models = AnswerModels()
        config = self._config(conversation_id, user, models)
        started = time.monotonic()
        deadline = started + settings.CHAT_REQUEST_TIMEOUT_SECONDS
        updates = self.graph.astream(
            turn_input,
            config=config,
            stream_mode=["updates", "messages"],
            # Domain agents run as nested graphs; their model tokens
            # are reported only with subgraphs on.
            subgraphs=True,
        )
        # Contact details wait for confirmation, so the live draft never
        # shows them (the confirmed answer does).
        draft_permissions = (
            user.permissions - {PII_READ}
            if settings.PII_CONFIRMATION_REQUIRED
            else user.permissions
        )
        tokens = _AnswerTokens(draft_permissions)

        try:
            while True:
                remaining = deadline - time.monotonic()

                if remaining <= 0:
                    raise TimeoutError

                try:
                    chunk = await asyncio.wait_for(
                        updates.__anext__(),
                        timeout=remaining,
                    )
                except StopAsyncIteration:
                    break

                namespace, mode, payload = chunk

                if mode == "messages":
                    for event in tokens.events_for(*payload):
                        yield event
                    continue

                # Progress comes from the supervisor graph's own nodes.
                if namespace:
                    continue

                for node, update in payload.items():
                    for event in self._events_for(node, update or {}):
                        if event[0] == "plan":
                            tokens.set_plan(event[1]["agents"])
                        yield event

            state = (await self.graph.aget_state(config)).values
            await self._audit_turn(user, conversation_id, message, started, state)
            # Recorded before the answer event, so reopening the
            # conversation right away already shows the details.
            summary = await self._finish_turn(
                conversation_id, state, started, earlier_ms, contact_choice, models
            )
            yield "answer", summary

        except TimeoutError:
            await self._audit_turn(user, conversation_id, message, started, error="timeout")
            yield (
                "error",
                {
                    "message": (
                        "The request did not finish within "
                        f"{settings.CHAT_REQUEST_TIMEOUT_SECONDS:.0f} seconds."
                    ),
                },
            )
        except Exception as exc:
            logger.exception("Chat stream failed")
            await self._audit_turn(
                user,
                conversation_id,
                message,
                started,
                error=type(exc).__name__,
            )
            yield "error", {"message": "The request failed. Please try again."}
        finally:
            await updates.aclose()
            await asyncio.to_thread(self._touch_sync, conversation_id)

    @staticmethod
    def _events_for(node: str, update: dict[str, Any]):
        """Translate one graph node update into public progress events."""

        if node == "route_request":
            plan = update.get("execution_plan") or {}
            agents = plan.get("agents") or []

            if agents:
                yield (
                    "plan",
                    {
                        "strategy": plan.get("strategy"),
                        "agents": agents,
                        "execution_order": plan.get("execution_order") or [],
                    },
                )

        elif node in ("run_domain_agent", "run_sequential_agent"):
            errors = update.get("errors") or {}

            for agent, status in (update.get("agent_status") or {}).items():
                data = {"agent": agent, "status": status}

                if agent in errors:
                    logger.warning("Agent %s failed: %s", agent, errors[agent])
                    data["error"] = public_agent_error(str(errors[agent]))

                yield "agent", data


class _AnswerTokens:
    """Picks, from every model token in a turn, those of the final answer.

    A one-agent plan's answer is that agent's last model call (the
    supervisor passes it through unchanged). A multi-agent plan's answer
    is written by the synthesis step; the agents' own answers are
    intermediate. Routing and handoff planning are structured output,
    never shown.
    """

    def __init__(self, permissions: Any = ()) -> None:
        self.source_tag: str | None = None
        self.source_name = ""
        self.message_id: str | None = None
        # The same personal-data masking as the final answer, applied
        # to the draft before any of it is sent.
        permissions = frozenset(permissions)
        self.masker = StreamMasker(lambda text: mask_sensitive(text, permissions))

    def set_plan(self, agents: list[str]) -> None:
        if len(agents) == 1:
            self.source_tag = f"{AGENT_TAG_PREFIX}{agents[0]}"
            self.source_name = agents[0]
        elif agents:
            self.source_tag = SYNTHESIS_TAG
            self.source_name = "supervisor"

    def events_for(self, chunk: Any, metadata: dict[str, Any]):
        if self.source_tag is None or not isinstance(chunk, AIMessageChunk):
            return
        if self.source_tag not in (metadata.get("tags") or []):
            return

        if chunk.id != self.message_id:
            # A new model call. If the previous one already showed text,
            # that text was not the final answer.
            if self.masker.has_sent:
                yield "token_reset", {}
            self.masker.restart()
            self.message_id = chunk.id

        if chunk.tool_call_chunks:
            # This call asks for tools: whatever it wrote is not the answer.
            if self.masker.has_sent:
                yield "token_reset", {}
            self.masker.restart()
            return

        text = chunk.content if isinstance(chunk.content, str) else ""
        # The last chunk of a model call: send what was held back.
        final = getattr(chunk, "chunk_position", None) == "last"
        if not text and not final:
            return
        for action, piece in self.masker.push(text, final=final):
            if action == "reset":
                yield "token_reset", {}
            else:
                yield "token", {"agent": self.source_name, "text": piece}
