import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { api, unwrap } from "@/lib/api/client";
import { isAbortError, isWaitError, toApiError, type ApiError } from "@/lib/api/errors";
import { useAskWait, waitFor } from "@/lib/ask-wait";

import { toSearchResult, type SearchResult } from "./result";

export type SearchState =
  | { status: "idle" }
  | { status: "searching"; query: string; startedAt: number }
  | { status: "done"; query: string; result: SearchResult; durationMs: number }
  | { status: "stopped"; query: string }
  | { status: "failed"; query: string; error: ApiError };

// The last answer, kept in the query cache so it is still there when
// the person comes back to the screen, and cleared with everything
// else when the session ends.
const LAST_SEARCH = ["documents", "last-search"] as const;

/**
 * One document search at a time: asking again or leaving the screen
 * stops the one running. The search is not stored on the server, so it
 * is not retried by itself. A rate limit starts the wait shared with
 * the assistant and other tabs (the server's limit is shared too).
 */
export function useDocumentSearch() {
  const queryClient = useQueryClient();
  const [state, setState] = useState<SearchState>(
    () => queryClient.getQueryData<SearchState>(LAST_SEARCH) ?? { status: "idle" },
  );
  const running = useRef<AbortController | null>(null);
  const waitSeconds = useAskWait();

  useEffect(() => () => running.current?.abort(), []);

  const search = useCallback(
    async (query: string) => {
      running.current?.abort();
      const controller = new AbortController();
      running.current = controller;
      const startedAt = Date.now();
      setState({ status: "searching", query, startedAt });

      try {
        const raw = await unwrap(
          api.POST("/api/v1/rag/query", { body: { query }, signal: controller.signal }),
        );
        const done: SearchState = {
          status: "done",
          query,
          result: toSearchResult(raw),
          durationMs: Date.now() - startedAt,
        };
        queryClient.setQueryData(LAST_SEARCH, done);
        setState(done);
      } catch (error) {
        // Stopped, replaced by a newer search, or the screen was left.
        if (controller.signal.aborted || isAbortError(error)) return;
        const failure = toApiError(error);
        if (isWaitError(failure)) waitFor(failure.retryAfterSeconds ?? 5);
        setState({ status: "failed", query, error: failure });
      } finally {
        if (running.current === controller) running.current = null;
      }
    },
    [queryClient],
  );

  const stop = useCallback(() => {
    running.current?.abort();
    running.current = null;
    setState((current) =>
      current.status === "searching" ? { status: "stopped", query: current.query } : current,
    );
  }, []);

  return { state, search, stop, waitSeconds };
}
