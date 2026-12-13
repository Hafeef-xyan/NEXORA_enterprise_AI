import { isAbortError, toApiError, type ApiError } from "@/lib/api/errors";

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
  /** The server refused the question before answering (rate limit,
   * a pending choice, a deleted conversation, no connection). Nothing
   * was stored, so the turn is removed and the error handed back. */
  onRejected?: (error: ApiError) => void;
}

export interface ResumeOptions {
  /** The paused turn: one of this tab's, or a stored question the
   * server says is waiting (a 409 on the next message). */
  turn: Turn;
  approve: boolean;
  onSettled?: (turn: Turn) => void;
}

interface RunOptions extends Omit<AskOptions, "question"> {
  message: string;
  approve?: boolean;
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
  /** Epoch ms before which the server will refuse another question. */
  private retryAt: number | null = null;
  private readonly listeners = new Set<() => void>();
  private readonly controllers = new Map<string, AbortController>();
  private count = 0;

  getTurns = (): readonly Turn[] => this.turns;

  getRetryAt = (): number | null => this.retryAt;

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
    void this.run(id, { ...options, message: options.question }, controller.signal);
    return id;
  }

  /** Show or hide the contact details a paused turn is waiting on. */
  resume({ turn, approve, onSettled }: ResumeOptions): string {
    const now = Date.now();
    const id = turn.id;
    if (this.turns.some((entry) => entry.id === id)) {
      this.dispatch(id, { type: "resumed", approve, now });
    } else {
      // A stored question: continue it as a live turn in its place. It
      // keeps the stored id, so the screen keeps the same block (and the
      // focus in it) while the answer arrives.
      this.turns = [
        ...this.turns,
        { ...turn, id, live: true, phase: "resuming", decision: approve, error: null },
      ];
      this.notify();
    }
    const controller = new AbortController();
    this.controllers.set(id, controller);
    void this.run(
      id,
      { conversationId: turn.conversationId, message: approve ? "yes" : "no", approve, onSettled },
      controller.signal,
    );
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
    this.retryAt = null;
    this.notify();
  }

  private async run(id: string, options: RunOptions, signal: AbortSignal): Promise<void> {
    let opened = false;
    try {
      const events = chatStream(
        {
          message: options.message,
          conversation_id: options.conversationId,
          approve: options.approve ?? null,
        },
        signal,
      );
      for await (const event of events) {
        opened = true;
        this.dispatch(id, { type: "event", event, now: Date.now() });
        if (event.event === "conversation") options.onConversation?.(event.data.conversation_id);
      }
      // The stream ended without an answer or error event.
      this.dispatch(id, { type: "failed", error: CLOSED_EARLY, now: Date.now() });
    } catch (error) {
      if (!opened && !isAbortError(error) && options.onRejected) {
        this.reject(id, toApiError(error), options.onRejected);
        return;
      }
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

  /** Refused before the stream opened: nothing was stored, so the turn
   * leaves the thread and the screen gets the error. */
  private reject(id: string, error: ApiError, onRejected: (error: ApiError) => void): void {
    this.controllers.delete(id);
    this.turns = this.turns.filter((turn) => turn.id !== id);
    if (error.code === "rate_limited" && error.retryAfterSeconds) {
      this.retryAt = Date.now() + error.retryAfterSeconds * 1000;
    }
    this.notify();
    onRejected(error);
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
