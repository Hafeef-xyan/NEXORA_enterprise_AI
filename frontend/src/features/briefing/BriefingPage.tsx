import { useQuery } from "@tanstack/react-query";
import { Link } from "@tanstack/react-router";
import { CalendarRange, MapPin } from "lucide-react";
import { useEffect, useRef } from "react";

import { useUser } from "@/features/auth/useSession";
import { DottieGreeter } from "@/features/dottie/DottieSpots";
import { coverageText, formatDate } from "@/features/insights/insights";
import { ReadAloud } from "@/features/voice/ReadAloud";
import { useSpeaking } from "@/features/voice/speech";
import { findAgent } from "@/lib/agents";
import { cx } from "@/lib/cx";
import { Button, Notice, Page, PageHeader, Skeleton } from "@/ui";

import { briefingQuery, periodLabel, sentence, type Briefing } from "./briefing";
import { markOpened } from "./opened";

/** A minute's read: the month so far, for this person's areas. */
export function BriefingPage() {
  const user = useUser();
  const query = useQuery(briefingQuery);
  const speaking = useSpeaking() !== null;
  const data = query.data;
  const loaded = data !== undefined;

  useEffect(() => {
    if (loaded) markOpened(user.user_id);
  }, [loaded, user.user_id]);

  return (
    <Page title="Daily briefing">
      <div className="flex items-end justify-between gap-4">
        <div className="min-w-0 flex-1">
          <PageHeader
            eyebrow="Workspace"
            title="Daily briefing"
            description="The month so far for the areas your role covers, from the same records the agents answer with."
          />
        </div>
        <DottieGreeter mood={speaking ? "speaking" : "hello"} />
      </div>
      {data ? (
        <BriefingView data={data} />
      ) : query.isError ? (
        <Notice
          tone="trouble"
          className="mt-8"
          title="The briefing didn’t load"
          requestId={query.error.requestId}
          action={
            <Button size="sm" onClick={() => void query.refetch()}>
              Try again
            </Button>
          }
        >
          {query.error.message}
        </Notice>
      ) : (
        <div role="status" className="mt-8 flex flex-col gap-4">
          <span className="sr-only">Loading the briefing</span>
          <Skeleton className="h-6 w-64" />
          <Skeleton className="h-24" />
          <Skeleton className="h-24" />
        </div>
      )}
    </Page>
  );
}

function BriefingView({ data }: { data: Briefing }) {
  const text = useRef<HTMLDivElement | null>(null);
  const period = periodLabel(data.start_date, data.as_of);
  const before = periodLabel(data.previous_start, data.previous_end);

  return (
    <>
      <p className="mt-8 flex flex-wrap items-center gap-x-4 gap-y-1 text-label text-ink-3">
        <span className="inline-flex items-center gap-1.5">
          <CalendarRange aria-hidden="true" className="size-4" />
          {period}, compared with {before}
        </span>
        <span className="inline-flex items-center gap-1.5">
          <MapPin aria-hidden="true" className="size-4" />
          {coverageText(data.branches_covered)}
        </span>
      </p>
      {!data.up_to_date && (
        <p className="mt-1.5 text-label text-ink-2">
          The records end on {formatDate(data.as_of)}, so that is the latest day here.
        </p>
      )}

      <div ref={text} className="mt-5 border-t border-rule">
        {data.areas.map((area) => {
          const agent = findAgent(area);
          return (
            <section
              key={area}
              aria-labelledby={`briefing-${area}`}
              className="grid gap-x-10 gap-y-2 border-b border-rule py-5 md:grid-cols-[9rem_1fr]"
            >
              <h2
                id={`briefing-${area}`}
                className="flex items-center gap-2 self-start font-sans text-ui font-semibold text-ink"
              >
                <span aria-hidden="true" className={cx("size-2 rounded-full", agent?.dotClass)} />
                {agent?.label}
              </h2>
              <ul className="flex flex-col gap-1.5 text-body text-ink-2">
                {data.figures
                  .filter((figure) => figure.area === area)
                  .map((figure) => {
                    const [start, shown, end] = sentence(figure, before);
                    return (
                      <li key={figure.key}>
                        {start}
                        <strong className="font-semibold text-ink tabular-nums">{shown}</strong>
                        {end}
                      </li>
                    );
                  })}
              </ul>
            </section>
          );
        })}
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-3">
        <ReadAloud id="briefing" answer={text} sensitive={data.areas.includes("hr")} />
        <p className="text-label text-ink-3">
          More detail is in{" "}
          <Link
            to="/insights"
            search={{ year: Number(data.as_of.slice(0, 4)) }}
            className="font-medium text-brand underline underline-offset-2 hover:text-brand-hover"
          >
            Insights
          </Link>
          , or{" "}
          <Link
            to="/"
            className="font-medium text-brand underline underline-offset-2 hover:text-brand-hover"
          >
            ask a question
          </Link>
          .
        </p>
      </div>
    </>
  );
}
