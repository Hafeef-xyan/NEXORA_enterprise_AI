import { Link } from "@tanstack/react-router";
import { ArrowRight, Bell } from "lucide-react";
import { useEffect } from "react";

import { headline, useAlerts } from "./alerts";

/** What changed, on the home screen, until the person has seen it. */
export default function AlertsInvite({ onNews }: { onNews: (news: boolean) => void }) {
  const { fresh, query } = useAlerts();
  const news = fresh.length > 0;
  useEffect(() => {
    onNews(news);
    return () => onNews(false);
  }, [news, onNews]);

  const [first] = fresh;
  if (!first || !query.data) return null;
  const more = fresh.length - 1;
  return (
    <Link
      to="/alerts"
      className="group mt-8 -mb-5 flex items-center gap-3 rounded-lg border border-rule bg-surface px-4 py-3 transition-colors hover:border-rule-strong"
    >
      <Bell aria-hidden="true" className="size-4 shrink-0 text-attention" />
      <span className="min-w-0 flex-1 text-ui text-ink">
        {headline(first, query.data.low_stock_units)}{" "}
        {more > 0 && (
          <span className="text-ink-3">
            And {more} more {more === 1 ? "alert" : "alerts"}.
          </span>
        )}
      </span>
      <ArrowRight
        aria-hidden="true"
        className="size-4 shrink-0 text-ink-3 transition-transform group-hover:translate-x-0.5"
      />
    </Link>
  );
}
