import { Link } from "@tanstack/react-router";
import { Search, X } from "lucide-react";
import { useEffect, useId, useMemo, useState } from "react";

import { Skeleton } from "@/ui";

import { groupByDay } from "./conversation-groups";
import {
  useConversations,
  useConversationSearch,
  useRunningConversations,
  type ConversationSummary,
} from "./queries";

// Wait this long after the last keystroke before asking the server.
const SEARCH_DELAY_MS = 250;

const itemClass =
  "group flex h-8 min-w-0 items-center gap-2 rounded-md px-2.5 text-ui text-ink-2 " +
  "transition-colors duration-150 hover:bg-sunk hover:text-ink pointer-coarse:h-11 " +
  "data-[status=active]:bg-surface data-[status=active]:text-ink " +
  "data-[status=active]:shadow-[inset_0_0_0_1px_var(--nx-rule)]";

/** The person's conversations in the rail, newest first, grouped by
 * day. A conversation still answering in this tab is marked. */
export function ConversationList({ onNavigate }: { onNavigate?: () => void }) {
  const headingId = useId();
  const conversations = useConversations();
  const running = useRunningConversations();
  const groups = useMemo(() => groupByDay(conversations.data ?? []), [conversations.data]);
  const [text, setText] = useState("");
  const [query, setQuery] = useState("");
  const found = useConversationSearch(query);

  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), SEARCH_DELAY_MS);
    return () => clearTimeout(timer);
  }, [text]);

  const searching = query.length > 0;
  // Only offer search once there is something to search.
  const searchable = (conversations.data?.length ?? 0) > 0 || text.length > 0;

  return (
    <nav aria-labelledby={headingId} className="mt-6">
      <h2 id={headingId} className="px-2.5 pb-1.5 font-sans text-caption font-medium text-ink-3">
        Conversations
      </h2>

      {searchable && (
        <div role="search" className="relative mb-3 px-1">
          <Search
            aria-hidden="true"
            className="pointer-events-none absolute top-1/2 left-3.5 size-3.5 -translate-y-1/2 text-ink-3"
          />
          <input
            type="search"
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Escape" && text) {
                event.preventDefault();
                setText("");
              }
            }}
            maxLength={200}
            aria-label="Search conversations"
            placeholder="Search conversations"
            className={
              "h-8 w-full rounded-md border border-rule bg-surface pr-8 pl-8 text-label text-ink " +
              "placeholder:text-ink-3 transition-colors duration-150 hover:border-rule-strong " +
              "focus-visible:border-brand focus-visible:ring-2 focus-visible:ring-focus/30 " +
              "focus-visible:outline-none pointer-coarse:h-11 [&::-webkit-search-cancel-button]:hidden"
            }
          />
          {text && (
            <button
              type="button"
              onClick={() => setText("")}
              aria-label="Clear search"
              className="absolute top-1/2 right-2 grid size-6 -translate-y-1/2 place-items-center rounded-sm text-ink-3 hover:text-ink"
            >
              <X aria-hidden="true" className="size-3.5" />
            </button>
          )}
        </div>
      )}

      {/* Only while a search is typed: it is there before the results
          arrive, so their count is announced, and the rail adds no
          empty live region to every screen. */}
      {text && (
        <p role="status" className="sr-only">
          {searching && found.data
            ? `${found.data.length} ${found.data.length === 1 ? "conversation" : "conversations"} found`
            : ""}
        </p>
      )}

      {searching ? (
        found.isError ? (
          <p className="px-2.5 text-label text-ink-3">
            The search didn’t work.{" "}
            <button
              type="button"
              onClick={() => void found.refetch()}
              className="font-medium text-ink-2 underline underline-offset-2 hover:text-ink"
            >
              Try again
            </button>
          </p>
        ) : !found.data ? (
          <div aria-busy="true" className="flex flex-col gap-2 px-2.5 pt-1">
            <span className="sr-only">Searching</span>
            <Skeleton className="h-3.5 w-4/5" />
            <Skeleton className="h-3.5 w-3/5" />
          </div>
        ) : found.data.length === 0 ? (
          <p className="px-2.5 text-label text-ink-3 [overflow-wrap:anywhere]">
            No titles or questions match “{query}”.
          </p>
        ) : (
          <ul
            aria-label="Search results"
            className={
              found.isPlaceholderData ? "flex flex-col gap-0.5 opacity-60" : "flex flex-col gap-0.5"
            }
          >
            {found.data.map((conversation) => (
              <ConversationItem
                key={conversation.id}
                conversation={conversation}
                answering={running.has(conversation.id)}
                onNavigate={onNavigate}
              />
            ))}
          </ul>
        )
      ) : conversations.isPending ? (
        <div aria-busy="true" className="flex flex-col gap-2 px-2.5 pt-1">
          <span className="sr-only">Loading conversations</span>
          <Skeleton className="h-3.5 w-4/5" />
          <Skeleton className="h-3.5 w-3/5" />
          <Skeleton className="h-3.5 w-2/3" />
        </div>
      ) : conversations.isError ? (
        <p className="px-2.5 text-label text-ink-3">
          Couldn’t load your conversations.{" "}
          <button
            type="button"
            onClick={() => void conversations.refetch()}
            className="font-medium text-ink-2 underline underline-offset-2 hover:text-ink"
          >
            Try again
          </button>
        </p>
      ) : groups.length === 0 ? (
        <p className="px-2.5 text-label text-ink-3">
          Your questions and answers will be kept here.
        </p>
      ) : (
        <div className="flex flex-col gap-3">
          {groups.map((group) => (
            <div key={group.label}>
              <h3 className="px-2.5 pb-1 text-caption text-ink-3">{group.label}</h3>
              <ul className="flex flex-col gap-0.5">
                {group.items.map((conversation) => (
                  <ConversationItem
                    key={conversation.id}
                    conversation={conversation}
                    answering={running.has(conversation.id)}
                    onNavigate={onNavigate}
                  />
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </nav>
  );
}

function ConversationItem({
  conversation,
  answering,
  onNavigate,
}: {
  conversation: ConversationSummary;
  answering: boolean;
  onNavigate?: () => void;
}) {
  return (
    <li>
      <Link
        to="/conversations/$conversationId"
        params={{ conversationId: conversation.id }}
        onClick={onNavigate}
        title={conversation.title}
        className={itemClass}
      >
        <span className="min-w-0 flex-1 truncate">{conversation.title}</span>
        {answering && (
          <span className="flex shrink-0 items-center">
            <span
              aria-hidden="true"
              className="size-1.5 animate-pulse-soft rounded-full bg-brand"
            />
            <span className="sr-only">, answering</span>
          </span>
        )}
      </Link>
    </li>
  );
}
