import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useId, useState, type FormEvent } from "react";

import { Button, IconButton, Textarea, useToast } from "@/ui";

import { useSendFeedback, type Rating } from "./queries";

// Ratings given in this tab, so they show before the conversation is
// read again. A reopened conversation brings the stored rating.
const given = new Map<string, Rating>();

/** Rate one stored answer. "Not helpful" asks what was wrong; rating
 * again replaces the earlier rating, as the API does. */
export function Feedback({
  conversationId,
  messageId,
  stored = null,
}: {
  conversationId: string;
  messageId: string;
  /** The person's rating as stored, from the reopened conversation. */
  stored?: Rating | null;
}) {
  const toast = useToast();
  const send = useSendFeedback();
  const commentId = useId();
  const [rating, setRating] = useState<Rating | null>(() => given.get(messageId) ?? stored);
  const [asking, setAsking] = useState(false);
  const [comment, setComment] = useState("");

  function rate(next: Rating, text?: string) {
    send.mutate(
      { conversationId, messageId, rating: next, comment: text },
      {
        onSuccess: () => {
          given.set(messageId, next);
          setRating(next);
          if (next === "down" && text === undefined) {
            setAsking(true);
            return;
          }
          setAsking(false);
          setComment("");
          toast({
            title: "Thanks for the feedback",
            description:
              next === "down"
                ? "Your comment goes to the NEXORA administrators."
                : "It helps the team see which answers work.",
            tone: "good",
          });
        },
        onError: (error) =>
          toast({
            title: "Couldn’t send your feedback",
            description: error.message,
            tone: "trouble",
          }),
      },
    );
  }

  function submitComment(event: FormEvent) {
    event.preventDefault();
    rate("down", comment.trim());
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-1" role="group" aria-label="Rate this answer">
        <IconButton
          label="Helpful"
          size="sm"
          aria-pressed={rating === "up"}
          disabled={send.isPending}
          onClick={() => rate("up")}
          className={rating === "up" ? "text-brand" : undefined}
          icon={
            <ThumbsUp
              aria-hidden="true"
              className="size-4"
              fill={rating === "up" ? "currentColor" : "none"}
            />
          }
        />
        <IconButton
          label="Not helpful"
          size="sm"
          aria-pressed={rating === "down"}
          disabled={send.isPending}
          onClick={() => rate("down")}
          className={rating === "down" ? "text-trouble" : undefined}
          icon={
            <ThumbsDown
              aria-hidden="true"
              className="size-4"
              fill={rating === "down" ? "currentColor" : "none"}
            />
          }
        />
      </div>

      {asking && (
        <form onSubmit={submitComment} className="flex max-w-xl flex-col gap-2">
          <label htmlFor={commentId} className="text-label font-medium text-ink">
            What was wrong or missing? <span className="font-normal text-ink-3">Optional</span>
          </label>
          <Textarea
            id={commentId}
            rows={2}
            maxLength={1000}
            value={comment}
            onChange={(event) => setComment(event.target.value)}
            placeholder="For example: the February figure looks too low."
            autoFocus
          />
          <div className="flex gap-2">
            <Button type="submit" size="sm" variant="primary" loading={send.isPending}>
              Send comment
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => {
                setAsking(false);
                setComment("");
              }}
            >
              Skip
            </Button>
          </div>
        </form>
      )}
    </div>
  );
}
