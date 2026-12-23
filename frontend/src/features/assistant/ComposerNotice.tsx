import { Link } from "@tanstack/react-router";
import { X } from "lucide-react";

import { type ApiError, isWaitError } from "@/lib/api/errors";
import { buttonClass, IconButton, Notice, type NoticeTone } from "@/ui";

import { formatClock } from "./format";

interface Message {
  tone: NoticeTone;
  title: string;
  body: string;
  showRequestId: boolean;
}

/** What a refused question means, in plain words. The server's message
 * is used where it is the clearest thing to say. */
function describe(error: ApiError): Message {
  switch (error.code) {
    case "rate_limited":
      return {
        tone: "attention",
        title: "Please wait a moment",
        body: error.message,
        showRequestId: false,
      };
    case "busy":
      return {
        tone: "attention",
        title: "NEXORA is busy",
        body: "Many people are asking questions right now. Your message is kept below.",
        showRequestId: false,
      };
    case "conflict":
      return {
        tone: "attention",
        title: "Finish the answer above first",
        body: "Choose whether to show the contact details, then send your message. It’s kept below.",
        showRequestId: false,
      };
    case "not_found":
      return {
        tone: "trouble",
        title: "This conversation no longer exists",
        body: "It may have been deleted in another tab. Your message is kept below.",
        showRequestId: false,
      };
    case "service_unavailable":
      return {
        tone: "trouble",
        title: "The assistant isn’t available right now",
        body: `${error.message} Your message is kept below; try again in a few minutes.`,
        showRequestId: true,
      };
    case "network_error":
      return {
        tone: "trouble",
        title: "Can’t reach NEXORA",
        body: "Check your connection, then send again. Your message is kept below.",
        showRequestId: false,
      };
    default:
      return {
        tone: "trouble",
        title: "Your question wasn’t sent",
        body: `${error.message} Your message is kept below.`,
        showRequestId: true,
      };
  }
}

/**
 * Shown above the composer when the server refused a question before
 * answering it. Nothing was stored, so the thread is unchanged and the
 * question is back in the composer. A rate limit or a busy model counts
 * down and clears itself.
 */
export function ComposerNotice({
  error,
  waitSeconds,
  onDismiss,
}: {
  error: ApiError;
  waitSeconds: number;
  onDismiss: () => void;
}) {
  const waiting = isWaitError(error) && waitSeconds > 0;
  if (isWaitError(error) && !waiting) return null;

  const message = describe(error);
  const seconds = error.retryAfterSeconds ?? waitSeconds;
  return (
    <Notice
      tone={message.tone}
      title={message.title}
      requestId={message.showRequestId ? error.requestId : null}
      action={
        error.code === "not_found" ? (
          <Link to="/" className={buttonClass({ size: "sm" })}>
            New conversation
          </Link>
        ) : waiting ? null : (
          <IconButton
            label="Dismiss"
            size="sm"
            onClick={onDismiss}
            icon={<X aria-hidden="true" className="size-4" />}
          />
        )
      }
    >
      <p>{message.body}</p>
      {waiting && (
        <p className="mt-1 font-medium text-ink">
          {/* The visible clock ticks; screen readers hear the wait once. */}
          <span aria-hidden="true">
            You can ask again in{" "}
            <span className="tabular-nums">{formatClock(waitSeconds * 1000)}</span>.
          </span>
          <span className="sr-only">
            You can ask again in {seconds} {seconds === 1 ? "second" : "seconds"}.
          </span>
        </p>
      )}
    </Notice>
  );
}
