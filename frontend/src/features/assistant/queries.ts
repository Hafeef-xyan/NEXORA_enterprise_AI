import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useRouter } from "@tanstack/react-router";
import { useCallback, useMemo, useSyncExternalStore } from "react";

import { api, unwrap, type Schema } from "@/lib/api/client";
import type { ApiError } from "@/lib/api/errors";

import { chatStore } from "./chat-store";
import { buildThread, storedTurns } from "./thread";
import { isSettled, type Turn } from "./turn";

export type ConversationSummary = Schema<"ConversationSummary">;

export const conversationKeys = {
  all: ["conversations"] as const,
  messages: (conversationId: string) => ["conversations", conversationId, "messages"] as const,
  search: (text: string) => ["conversations", "search", text] as const,
};

/** The caller's conversations, most recently active first. */
export function useConversations() {
  return useQuery({
    queryKey: conversationKeys.all,
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/conversations", { signal })),
  });
}

/** The caller's conversations whose title, or a question asked in
 * them, contains the text. Off while the text is empty. */
export function useConversationSearch(text: string) {
  return useQuery({
    queryKey: conversationKeys.search(text),
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/v1/conversations", { params: { query: { q: text } }, signal })),
    enabled: text.length > 0,
    // Keep the last results on screen while the next ones load.
    placeholderData: keepPreviousData,
    staleTime: 10_000,
  });
}

/** Rename a conversation; the list keeps its order. */
export function useRenameConversation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ conversationId, title }: { conversationId: string; title: string }) =>
      unwrap(
        api.PATCH("/api/v1/conversations/{conversation_id}", {
          params: { path: { conversation_id: conversationId } },
          body: { title },
        }),
      ),
    onSuccess: (renamed) => {
      queryClient.setQueryData<ConversationSummary[]>(conversationKeys.all, (list) =>
        list?.map((entry) =>
          entry.id === renamed.id ? { ...entry, title: renamed.title } : entry,
        ),
      );
      void queryClient.invalidateQueries({ queryKey: ["conversations", "search"] });
    },
  });
}

/** One conversation's stored messages. */
export function useMessages(conversationId: string) {
  return useQuery({
    queryKey: conversationKeys.messages(conversationId),
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/v1/conversations/{conversation_id}/messages", {
          params: { path: { conversation_id: conversationId } },
          signal,
        }),
      ),
  });
}

/** Seconds until the server accepts another question (after a 429),
 * shared with document search and other tabs. */
export { useAskWait } from "@/lib/ask-wait";

/** Every turn asked in this tab, re-rendering as they stream. */
export function useLiveTurns(): readonly Turn[] {
  return useSyncExternalStore(chatStore.subscribe, chatStore.getTurns, chatStore.getTurns);
}

/** Conversations with a turn still running in this tab. */
export function useRunningConversations(): ReadonlySet<string> {
  const turns = useLiveTurns();
  return useMemo(
    () =>
      new Set(
        turns
          .filter((turn) => turn.conversationId && !isSettled(turn))
          .map((turn) => turn.conversationId as string),
      ),
    [turns],
  );
}

/** The conversation's thread: stored turns merged with this tab's live
 * ones. Undefined until the stored messages have loaded. */
export function useThread(
  conversationId: string,
  messages: Schema<"ConversationMessage">[] | undefined,
) {
  const live = useLiveTurns();
  return useMemo(() => {
    if (!messages) return undefined;
    const mine = live.filter((turn) => turn.conversationId === conversationId);
    return buildThread(storedTurns(messages, conversationId), mine);
  }, [conversationId, messages, live]);
}

/** When a turn ends, refresh the list and the conversation's messages. */
function useRefreshAfter() {
  const queryClient = useQueryClient();
  return useCallback(
    (turn: Turn) => {
      void queryClient.invalidateQueries({ queryKey: conversationKeys.all, exact: true });
      if (turn.conversationId) {
        void queryClient.invalidateQueries({
          queryKey: conversationKeys.messages(turn.conversationId),
        });
      }
    },
    [queryClient],
  );
}

/**
 * Ask a question. A new conversation (conversationId null) opens at
 * its own address as soon as the server names it, if the person is
 * still on the new-conversation screen. When the turn ends, the list
 * and the stored messages are refreshed. A question the server refuses
 * before answering goes to `onRejected` and leaves no turn behind.
 */
export function useAsk() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const router = useRouter();
  const refresh = useRefreshAfter();

  return useCallback(
    ({
      question,
      conversationId,
      onRejected,
    }: {
      question: string;
      conversationId: string | null;
      onRejected?: (error: ApiError) => void;
    }) =>
      chatStore.ask({
        question,
        conversationId,
        onRejected,
        onConversation: (id) => {
          if (conversationId) return;
          void queryClient.invalidateQueries({ queryKey: conversationKeys.all, exact: true });
          if (router.state.location.pathname === "/") {
            void navigate({ to: "/conversations/$conversationId", params: { conversationId: id } });
          }
        },
        onSettled: refresh,
      }),
    [queryClient, navigate, router, refresh],
  );
}

/** Answer a contact-details pause: show (true) or keep hidden (false). */
export function useResume() {
  const refresh = useRefreshAfter();
  return useCallback(
    (turn: Turn, approve: boolean) => chatStore.resume({ turn, approve, onSettled: refresh }),
    [refresh],
  );
}

export function useDeleteConversation() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (conversationId: string) => {
      chatStore.stopConversation(conversationId);
      return unwrap(
        api.DELETE("/api/v1/conversations/{conversation_id}", {
          params: { path: { conversation_id: conversationId } },
        }),
      );
    },
    onSuccess: (_data, conversationId) => {
      queryClient.setQueryData<ConversationSummary[]>(conversationKeys.all, (list) =>
        list?.filter((entry) => entry.id !== conversationId),
      );
      queryClient.removeQueries({ queryKey: conversationKeys.messages(conversationId) });
    },
  });
}

export type Rating = "up" | "down";

export function useSendFeedback() {
  return useMutation({
    mutationFn: (input: {
      conversationId: string;
      messageId: string;
      rating: Rating;
      comment?: string;
    }) =>
      unwrap(
        api.POST("/api/v1/conversations/{conversation_id}/messages/{message_id}/feedback", {
          params: {
            path: { conversation_id: input.conversationId, message_id: input.messageId },
          },
          body: { rating: input.rating, comment: input.comment || null },
        }),
      ),
  });
}
