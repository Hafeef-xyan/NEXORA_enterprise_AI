import { cx } from "@/lib/cx";

/** The NEXORA mark and wordmark. */
export function NexoraMark({
  withWordmark = true,
  className,
}: {
  withWordmark?: boolean;
  className?: string;
}) {
  return (
    <span className={cx("inline-flex items-center gap-2", className)}>
      <svg viewBox="0 0 24 24" aria-hidden="true" className="size-6 shrink-0">
        <rect width="24" height="24" rx="6" className="fill-brand" />
        <path
          d="M7 17V7l10 10V7"
          fill="none"
          strokeWidth="2.2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="stroke-on-brand"
        />
      </svg>
      {withWordmark ? (
        <span className="font-display text-ui font-bold tracking-wide">NEXORA</span>
      ) : (
        <span className="sr-only">NEXORA</span>
      )}
    </span>
  );
}
