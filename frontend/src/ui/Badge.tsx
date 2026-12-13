import { CircleCheck, CircleX, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";

import { findAgent } from "@/lib/agents";
import { cx } from "@/lib/cx";

import { Spinner } from "./Spinner";

export type BadgeTone = "neutral" | "brand" | "signal" | "good" | "attention" | "trouble";

const tones: Record<BadgeTone, string> = {
  neutral: "bg-sunk text-ink-2",
  brand: "bg-brand-soft text-brand",
  signal: "bg-signal text-signal-ink",
  good: "bg-good-soft text-good",
  attention: "bg-attention-soft text-attention",
  trouble: "bg-trouble-soft text-trouble",
};

interface BadgeProps {
  tone?: BadgeTone;
  icon?: ReactNode;
  className?: string;
  children: ReactNode;
}

export function Badge({ tone = "neutral", icon, className, children }: BadgeProps) {
  return (
    <span
      className={cx(
        "inline-flex h-6 items-center gap-1.5 rounded-full px-2.5 text-label font-medium whitespace-nowrap",
        tones[tone],
        className,
      )}
    >
      {icon}
      {children}
    </span>
  );
}

export type Status = "good" | "attention" | "trouble" | "running";

const statusIcons: Record<Status, ReactNode> = {
  good: <CircleCheck aria-hidden="true" className="size-3.5" />,
  attention: <TriangleAlert aria-hidden="true" className="size-3.5" />,
  trouble: <CircleX aria-hidden="true" className="size-3.5" />,
  running: <Spinner className="size-3.5" />,
};

/** Status is never colour alone: each one has its own icon and the
 * label says it in words. */
export function StatusBadge({ status, children }: { status: Status; children: ReactNode }) {
  return (
    <Badge tone={status === "running" ? "brand" : status} icon={statusIcons[status]}>
      {children}
    </Badge>
  );
}

/** An agent's name with its identity colour. Unknown ids show neutral. */
export function AgentBadge({ agent, children }: { agent: string; children?: ReactNode }) {
  const known = findAgent(agent);
  return (
    <span className="inline-flex h-6 items-center gap-1.5 rounded-full border border-rule bg-surface pr-2.5 pl-2 text-label text-ink-2">
      <span
        aria-hidden="true"
        className={cx("size-2 shrink-0 rounded-full", known?.dotClass ?? "bg-ink-3")}
      />
      {children ?? known?.label ?? agent}
    </span>
  );
}
