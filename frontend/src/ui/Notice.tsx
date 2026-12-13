import { Check, CircleAlert, CircleCheck, Copy, Info, TriangleAlert } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";

import { cx } from "@/lib/cx";

import { IconButton } from "./Button";

export type NoticeTone = "info" | "good" | "attention" | "trouble";

const tones: Record<NoticeTone, { box: string; icon: ReactNode }> = {
  info: {
    box: "border-rule bg-surface text-ink",
    icon: <Info aria-hidden="true" className="size-4 text-ink-2" />,
  },
  good: {
    box: "border-transparent bg-good-soft text-ink",
    icon: <CircleCheck aria-hidden="true" className="size-4 text-good" />,
  },
  attention: {
    box: "border-transparent bg-attention-soft text-ink",
    icon: <TriangleAlert aria-hidden="true" className="size-4 text-attention" />,
  },
  trouble: {
    box: "border-transparent bg-trouble-soft text-ink",
    icon: <CircleAlert aria-hidden="true" className="size-4 text-trouble" />,
  },
};

interface NoticeProps {
  tone?: NoticeTone;
  title?: ReactNode;
  children?: ReactNode;
  /** The API's request id, shown so people can quote it to support. */
  requestId?: string | null;
  action?: ReactNode;
  className?: string;
}

/** An inline message inside the page: a failed request, a partial
 * answer, a warning. Trouble is announced to screen readers. */
export function Notice({
  tone = "info",
  title,
  children,
  requestId,
  action,
  className,
}: NoticeProps) {
  const style = tones[tone];
  return (
    <div
      role={tone === "trouble" ? "alert" : "status"}
      className={cx("flex gap-3 rounded-md border px-3.5 py-3", style.box, className)}
    >
      <span className="mt-0.5 shrink-0">{style.icon}</span>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        {title && <p className="font-medium">{title}</p>}
        {children && <div className="text-ink-2">{children}</div>}
        {requestId && <RequestId value={requestId} />}
      </div>
      {action && <div className="shrink-0 self-center">{action}</div>}
    </div>
  );
}

function RequestId({ value }: { value: string }) {
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 1600);
    return () => clearTimeout(timer);
  }, [copied]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
    } catch {
      // Clipboard refused: the id stays visible to copy by hand.
    }
  }

  return (
    <p className="flex items-center gap-1 text-label text-ink-3">
      Reference <span className="font-mono text-caption break-all">{value}</span>
      <IconButton
        size="xs"
        label={copied ? "Copied" : "Copy reference"}
        icon={
          copied ? (
            <Check aria-hidden="true" className="size-3.5" />
          ) : (
            <Copy aria-hidden="true" className="size-3.5" />
          )
        }
        onClick={copy}
      />
    </p>
  );
}
