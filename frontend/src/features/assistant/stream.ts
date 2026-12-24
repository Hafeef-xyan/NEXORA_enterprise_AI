import { API_BASE_URL, authFetch, type Schema } from "@/lib/api/client";
import { ApiError, apiErrorFromResponse, isAbortError, toApiError } from "@/lib/api/errors";

import { readSse } from "./sse";

/** The final answer of a turn: the stream's answer event, or POST /chat. */
export type ChatAnswer = Schema<"ChatResponse">;
export type DocumentSource = Schema<"DocumentSource">;

export type Strategy = "single" | "parallel" | "sequential";

/** How an answer was made when no agent ran: a fixed reply to a
 * greeting or thanks, a question the person's role does not allow, or
 * nothing NEXORA could look up. */
export type NoAgents = "small_talk" | "denied" | "none";

/**
 * Events of POST /api/v1/chat/stream, as ChatService.chat_stream sends
 * them (backend/app/services/chat_service.py). The OpenAPI schema does
 * not describe stream events, so they are typed here.
 */
export type ChatEvent =
  | { event: "conversation"; data: { conversation_id: string } }
  | {
      event: "plan";
      data: { strategy: Strategy; agents: string[]; execution_order: string[] };
    }
  /** The next piece of the answer as it is written. */
  | { event: "token"; data: { agent: string; text: string } }
  /** Discard the draft so far: it was not the answer after all. */
  | { event: "token_reset"; data: Record<string, never> }
  /** One agent finished ("completed") or failed. */
  | { event: "agent"; data: { agent: string; status: string; error?: string } }
  /** The final text and turn summary; it replaces the draft. */
  | { event: "answer"; data: ChatAnswer }
  /** The turn failed; always the last event. */
  | { event: "error"; data: { message: string } };

const KNOWN_EVENTS = new Set<string>([
  "conversation",
  "plan",
  "token",
  "token_reset",
  "agent",
  "answer",
  "error",
]);

export interface ChatStreamRequest {
  message: string;
  conversation_id?: string | null;
  approve?: boolean | null;
}

async function errorBody(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return undefined;
  }
}

/**
 * Ask a question and yield the turn's events as they arrive.
 *
 * Errors the API returns before the stream opens (unknown conversation,
 * a pending yes/no, the rate limit) are thrown as ApiError, like any
 * other call. Aborting `signal` stops the request and throws an
 * AbortError; the server frees the caller's chat slot when the
 * connection closes. Unknown events and unreadable data are skipped.
 */
export async function* chatStream(
  body: ChatStreamRequest,
  signal: AbortSignal,
): AsyncGenerator<ChatEvent> {
  const request = new Request(`${API_BASE_URL}/api/v1/chat/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
    body: JSON.stringify(body),
    credentials: "include",
    signal,
  });

  let response: Response;
  try {
    response = await authFetch(request);
  } catch (error) {
    if (isAbortError(error)) throw error;
    throw toApiError(error);
  }

  if (!response.ok) throw apiErrorFromResponse(response, await errorBody(response));
  if (!response.body) throw new ApiError({ status: response.status, code: "unknown_error" });

  try {
    for await (const message of readSse(response.body)) {
      if (!KNOWN_EVENTS.has(message.event)) continue;
      let data: unknown;
      try {
        data = JSON.parse(message.data);
      } catch {
        continue;
      }
      yield { event: message.event, data } as ChatEvent;
    }
  } catch (error) {
    if (isAbortError(error) || signal.aborted) {
      throw signal.reason instanceof DOMException
        ? signal.reason
        : new DOMException("The request was stopped.", "AbortError");
    }
    throw toApiError(error);
  }
}
