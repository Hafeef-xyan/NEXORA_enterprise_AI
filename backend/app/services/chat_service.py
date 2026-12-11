"""Chat on top of the supervisor graph, plus conversation management.

Each conversation is one LangGraph thread: its id is the thread_id, its
messages live in the checkpointer (Postgres), and the app_conversations
table records who owns it so users only see their own conversations.
"""

import asyncio
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from sqlalchemy import select

from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.models import Conversation


logger = logging.getLogger(__name__)

TITLE_MAX_CHARS = 80
GRAPH_RECURSION_LIMIT = 50


@dataclass(frozen=True)
class UserContext:
    """Trusted identity of the caller. Never taken from the request body."""

    user_id: str
    role: str
    permissions: list[str] = field(default_factory=list)


class ConversationNotFoundError(LookupError):
    """The conversation does not exist or belongs to another user."""


class ChatTimeoutError(TimeoutError):
    """The whole chat request took longer than allowed."""


def _make_title(message: str) -> str:
    title = " ".join(message.split())

    if len(title) > TITLE_MAX_CHARS:
        title = title[: TITLE_MAX_CHARS - 3].rstrip() + "..."

    return title or "New conversation"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _summarize_turn(conversation_id: str, state: dict[str, Any]) -> dict[str, Any]:
    """The public result of one chat turn, taken from the final graph state."""

    plan = state.get("execution_plan") or {}

    return {
        "conversation_id": conversation_id,
        "answer": state.get("final_response") or "",
        "agents": list(state.get("active_agents") or []),
        "strategy": plan.get("strategy", "none"),
        "agent_status": dict(state.get("agent_status") or {}),
        "errors": dict(state.get("errors") or {}),
        "needs_clarification": bool(state.get("pending_clarification")),
    }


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

    def _list_sync(self, user: UserContext) -> list[dict[str, Any]]:
        with SessionLocal() as db:
            rows = db.scalars(
                select(Conversation)
                .where(Conversation.user_id == user.user_id)
                .order_by(Conversation.updated_at.desc())
            ).all()

            return [
                {
                    "id": row.id,
                    "title": row.title,
                    "created_at": row.created_at,
                    "updated_at": row.updated_at,
                }
                for row in rows
            ]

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

    async def list_conversations(self, user: UserContext) -> list[dict[str, Any]]:
        return await asyncio.to_thread(self._list_sync, user)

    async def get_messages(
        self,
        user: UserContext,
        conversation_id: str,
    ) -> list[dict[str, Any]]:
        await asyncio.to_thread(self._require_owned_sync, user, conversation_id)

        snapshot = await self.graph.aget_state(self._config(conversation_id))
        messages = (snapshot.values or {}).get("messages", [])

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
                }
            )

        return result

    async def delete_conversation(
        self,
        user: UserContext,
        conversation_id: str,
    ) -> None:
        await asyncio.to_thread(self._require_owned_sync, user, conversation_id)
        await self.checkpointer.adelete_thread(conversation_id)
        await asyncio.to_thread(self._delete_row_sync, conversation_id)

    # ---- Chat ------------------------------------------------------------

    @staticmethod
    def _config(conversation_id: str) -> dict[str, Any]:
        return {
            "recursion_limit": GRAPH_RECURSION_LIMIT,
            "configurable": {"thread_id": conversation_id},
        }

    @staticmethod
    def _graph_input(user: UserContext, message: str) -> dict[str, Any]:
        return {
            "messages": [HumanMessage(content=message)],
            # Trusted identity for later authorization checks.
            "user_id": user.user_id,
            "role": user.role,
            "permissions": list(user.permissions),
        }

    async def chat(
        self,
        user: UserContext,
        message: str,
        conversation_id: str | None = None,
    ) -> dict[str, Any]:
        """Run one chat turn and return the final answer."""

        conversation_id = await asyncio.to_thread(
            self._get_or_create_sync,
            user,
            conversation_id,
            message,
        )

        try:
            state = await asyncio.wait_for(
                self.graph.ainvoke(
                    self._graph_input(user, message),
                    config=self._config(conversation_id),
                ),
                timeout=settings.CHAT_REQUEST_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError as exc:
            raise ChatTimeoutError(
                "The request did not finish within "
                f"{settings.CHAT_REQUEST_TIMEOUT_SECONDS:.0f} seconds."
            ) from exc
        finally:
            await asyncio.to_thread(self._touch_sync, conversation_id)

        return _summarize_turn(conversation_id, state)

    async def chat_stream(
        self,
        user: UserContext,
        message: str,
        conversation_id: str | None = None,
    ) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        """Run one chat turn and yield (event, data) progress events.

        Events, in order:
          conversation  - the conversation id (new or existing)
          plan          - which agents will run and how
          agent         - one agent finished or failed
          answer        - the final answer and turn summary
          error         - the turn failed (last event)
        """

        conversation_id = await asyncio.to_thread(
            self._get_or_create_sync,
            user,
            conversation_id,
            message,
        )

        yield "conversation", {"conversation_id": conversation_id}

        config = self._config(conversation_id)
        deadline = time.monotonic() + settings.CHAT_REQUEST_TIMEOUT_SECONDS
        updates = self.graph.astream(
            self._graph_input(user, message),
            config=config,
            stream_mode="updates",
        )

        try:
            while True:
                remaining = deadline - time.monotonic()

                if remaining <= 0:
                    raise asyncio.TimeoutError

                try:
                    chunk = await asyncio.wait_for(
                        updates.__anext__(),
                        timeout=remaining,
                    )
                except StopAsyncIteration:
                    break

                for node, update in chunk.items():
                    for event in self._events_for(node, update or {}):
                        yield event

            state = (await self.graph.aget_state(config)).values
            yield "answer", _summarize_turn(conversation_id, state)

        except asyncio.TimeoutError:
            yield "error", {
                "message": (
                    "The request did not finish within "
                    f"{settings.CHAT_REQUEST_TIMEOUT_SECONDS:.0f} seconds."
                ),
            }
        except Exception:
            logger.exception("Chat stream failed")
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
                yield "plan", {
                    "strategy": plan.get("strategy"),
                    "agents": agents,
                    "execution_order": plan.get("execution_order") or [],
                }

        elif node in ("run_domain_agent", "run_sequential_agent"):
            errors = update.get("errors") or {}

            for agent, status in (update.get("agent_status") or {}).items():
                data = {"agent": agent, "status": status}

                if agent in errors:
                    data["error"] = errors[agent]

                yield "agent", data
