import { MessageCircleQuestion, ShieldAlert } from "lucide-react";
import { useId, type ReactNode } from "react";

import { cx } from "@/lib/cx";
import { Button } from "@/ui";

import { Markdown } from "./Markdown";

/** A card that waits on the person: amber, the "paused for you" color,
 * never the error red. */
function PauseCard({
  icon,
  title,
  children,
  className,
}: {
  icon: ReactNode;
  title: string;
  children: ReactNode;
  className?: string;
}) {
  const titleId = useId();
  return (
    <section
      aria-labelledby={titleId}
      className={cx(
        "rounded-lg border border-attention/35 bg-attention-soft px-4 py-3.5 text-ink",
        className,
      )}
    >
      <h3
        id={titleId}
        className="flex items-center gap-2 text-label font-semibold text-attention [&_svg]:size-4 [&_svg]:shrink-0"
      >
        {icon}
        {title}
      </h3>
      <div className="mt-2">{children}</div>
    </section>
  );
}

/** The supervisor asked for a detail before choosing agents. The
 * person's next message is the reply; the server resumes with it. */
export function ClarificationCard({
  question,
  waiting,
  onReply,
}: {
  question: string;
  /** Still the latest turn: the reply has not been sent. */
  waiting: boolean;
  onReply?: () => void;
}) {
  return (
    <PauseCard
      icon={<MessageCircleQuestion aria-hidden="true" />}
      title="NEXORA needs one more detail"
    >
      <Markdown className="text-body">{question}</Markdown>
      {waiting && (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2">
          {onReply && (
            <Button size="sm" onClick={onReply}>
              Reply
            </Button>
          )}
          <p className="text-label text-ink-2">
            Your reply in the box below continues this question.
          </p>
        </div>
      )}
    </PauseCard>
  );
}

/**
 * The answer has personal contact details the person may see, shown
 * only after they choose to. The preview above has them hidden. The
 * choice is recorded in the audit log by the server.
 */
export function ConfirmContactsCard({
  hasPreview,
  decision,
  busy,
  error,
  onDecide,
}: {
  /** The masked answer is shown above the card. */
  hasPreview: boolean;
  /** The choice being applied, while it is applied. */
  decision: boolean | null;
  busy: boolean;
  /** Why the last choice did not go through. */
  error: string | null;
  onDecide: (approve: boolean) => void;
}) {
  return (
    <PauseCard
      icon={<ShieldAlert aria-hidden="true" />}
      title="This answer includes personal contact details"
    >
      <p className="text-ui text-ink-2">
        {hasPreview
          ? "Emails and phone numbers are hidden in the answer above. "
          : "Your question above is waiting on this choice before its answer is shown. "}
        Show them only if you need them for your work. Your choice is recorded in the audit log.
      </p>
      {error && <p className="mt-2 text-ui text-trouble">{error}</p>}
      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          size="sm"
          variant="primary"
          loading={busy && decision === true}
          disabled={busy}
          onClick={() => onDecide(true)}
        >
          Show contact details
        </Button>
        <Button
          size="sm"
          loading={busy && decision === false}
          disabled={busy}
          onClick={() => onDecide(false)}
        >
          Keep hidden
        </Button>
      </div>
    </PauseCard>
  );
}
