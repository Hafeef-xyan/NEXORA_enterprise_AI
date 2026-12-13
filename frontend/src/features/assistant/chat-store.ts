import { isAbortError, toApiError } from "@/lib/api/errors";

import { chatStream } from "./stream";
import { isSettled, newTurn, turnReducer, type Turn, type TurnAction } from "./turn";

export interface AskOptions {
  question: string;
  /** Continue this conversation; null starts a new one. */
  conversationId: string | null;
  /** The server named the conversation (new or existing). */
  onConversation?: (conversationId: string) => void;
  /** The turn ended, however it ended. */
  onSettled?: (turn: Turn) => void;
}

const CLOSED_EARLY = {
  message: "The connection closed before the answer arrived. Please try again.",
  code: "network_error",
  requestId: null,
};

/**
 * The turns asked in this tab, outside React: a turn keeps streaming
 * when its screen changes (home to the new conversation's address) and
 * the rail can show which conversations are still answering. Screens
 * read it with useSyncExternalStore (queries.ts).
 */
export class ChatStore {
  private turns: readonly Turn[] = [];
  private readonly listeners = new Set<() => void>();
  private readonly controllers = new Map<string, AbortController>();
  private count = 0;

  getTurns = (): readonly Turn[] => this.turns;

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  /** Ask a question; returns the new turn's id. */
  ask(options: AskOptions): string {
    this.count += 1;
    const id = `turn-${this.count}`;
    const controller = new AbortController();
    this.controllers.set(id, controller);
    this.turns = [...this.turns, newTurn(id, options.question, options.conversationId, Date.now())];
    this.notify();
    void this.run(id, options, controller.signal);
    return id;
  }

  /** Stop a running turn. The server stops when the connection closes. */
  stop(id: string): void {
    this.controllers.get(id)?.abort();
  }

  /** Stop every running turn of a conversation (before deleting it). */
  stopConversation(conversationId: string): void {
    for (const turn of this.turns) {
      if (turn.conversationId === conversationId && !isSettled(turn)) this.stop(turn.id);
    }
  }

  /** Tests: stop everything and forget all turns. */
  reset(): void {
    for (const controller of this.controllers.values()) controller.abort();
    this.controllers.clear();
    this.turns = [];
    this.notify();
  }

  private async run(id: string, options: AskOptions, signal: AbortSignal): Promise<void> {
    try {
      const events = chatStream(
        { message: options.question, conversation_id: options.conversationId },
        signal,
      );
      for await (const event of events) {
        this.dispatch(id, { type: "event", event, now: Date.now() });
        if (event.event === "conversation") options.onConversation?.(event.data.conversation_id);
      }
      // The stream ended without an answer or error event.
      this.dispatch(id, { type: "failed", error: CLOSED_EARLY, now: Date.now() });
    } catch (error) {
      this.dispatch(
        id,
        isAbortError(error)
          ? { type: "stopped", now: Date.now() }
          : { type: "failed", error: toApiError(error), now: Date.now() },
      );
    } finally {
      this.controllers.delete(id);
      const turn = this.turns.find((entry) => entry.id === id);
      if (turn) options.onSettled?.(turn);
    }
  }

  private dispatch(id: string, action: TurnAction): void {
    let changed = false;
    this.turns = this.turns.map((turn) => {
      if (turn.id !== id) return turn;
      const next = turnReducer(turn, action);
      changed ||= next !== turn;
      return next;
    });
    if (changed) this.notify();
  }

  private notify(): void {
    for (const listener of this.listeners) listener();
  }
}

export const chatStore = new ChatStore();
