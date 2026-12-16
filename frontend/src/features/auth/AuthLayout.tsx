import type { ReactNode } from "react";

import { AGENTS } from "@/lib/agents";
import { cx } from "@/lib/cx";
import { NexoraMark, ThemeSwitcher } from "@/ui";

/** The pages people see before they're signed in: sign in, forgot
 * password, and the reset and invitation links. One narrow column, the
 * mark above it, the agents and theme in the footer. */
export function AuthLayout({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="flex min-h-dvh flex-col bg-bg">
      <title>{`${title} · NEXORA`}</title>
      <main className="flex flex-1 items-center justify-center px-6 py-12">
        <div className="w-full max-w-[380px]">
          <NexoraMark />
          {children}
        </div>
      </main>

      <footer className="flex flex-wrap items-center justify-between gap-4 border-t border-rule px-6 py-4">
        <p className="flex flex-wrap items-center gap-x-4 gap-y-1 text-label text-ink-3">
          <span className="text-ink-2">Agents</span>
          {AGENTS.map((agent) => (
            <span key={agent.id} className="inline-flex items-center gap-1.5">
              <span aria-hidden="true" className={cx("size-2 rounded-full", agent.dotClass)} />
              {agent.label}
            </span>
          ))}
        </p>
        <ThemeSwitcher compact />
      </footer>
    </div>
  );
}

/** The page heading and the line under it, spaced like sign-in. */
export function AuthHeading({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <>
      <h1 className="mt-12 text-heading font-semibold text-ink">{title}</h1>
      {children && <p className="mt-2 text-body text-ink-2">{children}</p>}
    </>
  );
}
