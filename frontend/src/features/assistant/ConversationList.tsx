import { Link } from "@tanstack/react-router";
import { useId, useMemo } from "react";

import { Skeleton } from "@/ui";

import { groupByDay } from "./conversation-groups";
import { useConversations, useRunningConversations } from "./queries";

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

  return (
    <nav aria-labelledby={headingId} className="mt-6">
      <h2 id={headingId} className="px-2.5 pb-1.5 font-sans text-caption font-medium text-ink-3">
        Conversations
      </h2>

      {conversations.isPending ? (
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
                {group.items.map((conversation) => {
                  const answering = running.has(conversation.id);
                  return (
                    <li key={conversation.id}>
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
                })}
              </ul>
            </div>
          ))}
        </div>
      )}
    </nav>
  );
}
