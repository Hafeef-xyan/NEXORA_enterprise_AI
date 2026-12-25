import { Link } from "@tanstack/react-router";
import { ArrowRight } from "lucide-react";

import { useUser } from "@/features/auth/useSession";
import { Badge } from "@/ui";

import { openedToday } from "./opened";

/** The way to the daily briefing from the home screen. It asks for no
 * figures itself. */
export function BriefingInvite() {
  const user = useUser();
  return (
    <Link
      to="/briefing"
      className="group mt-8 flex items-center justify-between gap-4 rounded-lg border border-rule bg-surface px-4 py-3 transition-colors hover:border-rule-strong"
    >
      <span className="min-w-0">
        <span className="flex flex-wrap items-center gap-2 text-ui font-semibold text-ink">
          Your daily briefing {!openedToday(user.user_id) && <Badge>New today</Badge>}
        </span>{" "}
        <span className="mt-0.5 block text-label text-ink-3">
          The figures that matter for your role, in under a minute.
        </span>
      </span>
      <ArrowRight
        aria-hidden="true"
        className="size-4 shrink-0 text-ink-3 transition-transform group-hover:translate-x-0.5"
      />
    </Link>
  );
}
