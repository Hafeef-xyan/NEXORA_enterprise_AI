import { http, HttpResponse } from "msw";

import type { Schema } from "@/lib/api/client";

import { apiError } from "./fake-backend";
import { server } from "./server";

type StoredMessage = Schema<"ConversationMessage">;
type ChatAnswer = Schema<"ChatResponse">;

export interface FakeConversation {
  id: string;
  title: string;
  updated_at?: string;
  messages: StoredMessage[];
}

/** One server-sent event, framed as sse-starlette frames it (CRLF). */
export interface Frame {
  event: string;
  data: unknown;
}

export interface Reply {
  /** Sent in order, as soon as the request arrives. */
  frames: Frame[];
  /** Keep the connection open after the frames, until the client stops. */
  hold?: boolean;
}

const encoder = new TextEncoder();

function frame({ event, data }: Frame): Uint8Array {
  return encoder.encode(`event: ${event}\r\ndata: ${JSON.stringify(data)}\r\n\r\n`);
}

/** A full answer, as the API sends it in the final "answer" event. */
export function answerEvent(overrides: Partial<ChatAnswer> = {}): Frame {
  return {
    event: "answer",
    data: {
      conversation_id: "c-new",
      message_id: "m-new",
      answer: "Done.",
      agents: [],
      strategy: "none",
      agent_status: {},
      errors: {},
      needs_clarification: false,
      interrupt: null,
      sources: [],
      duration_ms: 1200,
      ...overrides,
    } satisfies ChatAnswer,
  };
}

/**
 * The conversations API and the chat stream, in memory. Each question
 * sent to the stream gets the next reply from `replies`; a new
 * conversation takes the id in the reply's "conversation" event.
 */
export function fakeChat({
  conversations = [],
  replies = [],
}: {
  conversations?: FakeConversation[];
  replies?: (Reply | (() => Response))[];
} = {}) {
  const state = {
    // Deep copies: answers stored during one test must not leak into
    // another test's conversation through a shared fixture.
    conversations: conversations.map((conversation) => ({
      updated_at: "2026-12-13T09:00:00Z",
      ...structuredClone(conversation),
    })),
    asked: [] as { message: string; conversation_id: string | null; approve?: boolean | null }[],
    feedback: [] as { messageId: string; rating: string; comment: string | null }[],
    deleted: [] as string[],
  };
  const pending = [...replies];
  const find = (id: string | readonly string[] | undefined) =>
    state.conversations.find((conversation) => conversation.id === id);
  const signedIn = (request: Request) => request.headers.has("Authorization");
  const notAuthenticated = () => apiError(401, "unauthorized", "Not authenticated.");
  const notFound = () => apiError(404, "not_found", "Conversation not found.");

  server.use(
    http.get("*/api/v1/conversations", ({ request }) => {
      if (!signedIn(request)) return notAuthenticated();
      // Like the server: the title or any question asked, case ignored.
      const q = new URL(request.url).searchParams.get("q")?.trim().toLowerCase();
      const matches = (conversation: FakeConversation) =>
        !q ||
        conversation.title.toLowerCase().includes(q) ||
        conversation.messages.some(
          (message) => message.role === "user" && message.content.toLowerCase().includes(q),
        );
      return HttpResponse.json(
        state.conversations.filter(matches).map(({ id, title, updated_at }) => ({
          id,
          title,
          created_at: updated_at,
          updated_at,
        })),
      );
    }),

    http.get("*/api/v1/conversations/:id/messages", ({ request, params }) => {
      if (!signedIn(request)) return notAuthenticated();
      const conversation = find(params.id);
      return conversation ? HttpResponse.json(conversation.messages) : notFound();
    }),

    http.patch("*/api/v1/conversations/:id", async ({ request, params }) => {
      if (!signedIn(request)) return notAuthenticated();
      const conversation = find(params.id);
      if (!conversation) return notFound();
      const { title } = (await request.json()) as { title: string };
      conversation.title = title.split(/\s+/).filter(Boolean).join(" ");
      return HttpResponse.json({
        id: conversation.id,
        title: conversation.title,
        created_at: conversation.updated_at,
        updated_at: conversation.updated_at,
      });
    }),

    http.delete("*/api/v1/conversations/:id", ({ request, params }) => {
      if (!signedIn(request)) return notAuthenticated();
      if (!find(params.id)) return notFound();
      state.conversations = state.conversations.filter((entry) => entry.id !== params.id);
      state.deleted.push(String(params.id));
      return new HttpResponse(null, { status: 204 });
    }),

    http.post(
      "*/api/v1/conversations/:id/messages/:messageId/feedback",
      async ({ request, params }) => {
        if (!signedIn(request)) return notAuthenticated();
        const body = (await request.json()) as { rating: string; comment: string | null };
        state.feedback.push({ messageId: String(params.messageId), ...body });
        return new HttpResponse(null, { status: 204 });
      },
    ),

    http.post("*/api/v1/chat/stream", async ({ request }) => {
      if (!signedIn(request)) return notAuthenticated();
      const body = (await request.json()) as {
        message: string;
        conversation_id: string | null;
        approve?: boolean | null;
      };
      state.asked.push(body);
      const reply = pending.shift();
      if (!reply) throw new Error("fakeChat: no reply left for this question");
      if (typeof reply === "function") return reply();

      const conversationId =
        body.conversation_id ??
        (
          reply.frames.find((entry) => entry.event === "conversation")?.data as
            { conversation_id: string } | undefined
        )?.conversation_id ??
        "c-new";
      // The server stores the question and names the conversation first.
      let conversation = find(conversationId);
      if (!conversation) {
        conversation = {
          id: conversationId,
          title: body.message.slice(0, 80),
          updated_at: "2026-12-13T10:00:00Z",
          messages: [],
        };
        state.conversations.unshift(conversation);
      }
      // A yes/no on a contact-details pause resumes the paused answer;
      // the server stores no message for it.
      if (body.approve == null) {
        conversation.messages.push({ id: null, role: "user", content: body.message });
      }
      const final = reply.frames.find((entry) => entry.event === "answer")?.data as
        ChatAnswer | undefined;
      if (final) {
        // Whatever the conversation waited for is answered: an answer
        // waiting on contact details gives way to the final one, and a
        // clarifying question stops waiting.
        conversation.messages = conversation.messages
          .filter((message) => !(message.pending && message.id === null))
          .map((message) => (message.pending ? { ...message, pending: null } : message));
      }
      const details = final && {
        agents: final.agents,
        strategy: final.strategy,
        agent_status: final.agent_status,
        errors: final.errors,
        sources: final.sources,
        duration_ms: final.duration_ms ?? null,
        agent_ms: {},
        contact_choice: null,
      };
      if (final?.message_id) {
        conversation.messages.push({
          id: final.message_id,
          role: "assistant",
          content: final.answer,
          details,
        });
      } else if (final?.interrupt) {
        const clarifying = final.interrupt.type === "clarification";
        conversation.messages.push({
          // A clarifying question is stored; an answer waiting on
          // contact details is not yet, so it has no id.
          id: clarifying ? `clarify-${conversation.messages.length}` : null,
          role: "assistant",
          content: final.answer,
          details: clarifying ? null : details,
          pending: final.interrupt,
        });
      }

      const stream = new ReadableStream<Uint8Array>({
        start(controller) {
          for (const entry of reply.frames) controller.enqueue(frame(entry));
          if (!reply.hold) {
            controller.close();
            return;
          }
          request.signal.addEventListener("abort", () => {
            try {
              controller.close();
            } catch {
              // Already closed by the client.
            }
          });
        },
      });
      return new HttpResponse(stream, {
        headers: { "Content-Type": "text/event-stream; charset=utf-8" },
      });
    }),
  );

  return state;
}
