import type { ReactNode } from "react";

export function Kbd({ children }: { children: ReactNode }) {
  return (
    <kbd className="inline-flex h-5 items-center rounded-sm border border-rule bg-surface px-1.5 font-mono text-caption text-ink-3">
      {children}
    </kbd>
  );
}
