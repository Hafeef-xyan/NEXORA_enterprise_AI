import { RotateCw } from "lucide-react";

import { useNow } from "@/lib/useNow";
import { Button, Notice, Page, PageHeader, Skeleton, Spinner, StatusBadge } from "@/ui";

import type { ComponentHealth } from "./parse";
import { useLiveness, useReadiness } from "./queries";

function ago(ms: number): string {
  const seconds = Math.max(0, Math.round(ms / 1000));
  if (seconds < 5) return "just now";
  if (seconds < 60) return `${seconds} seconds ago`;
  const minutes = Math.round(seconds / 60);
  return minutes === 1 ? "a minute ago" : `${minutes} minutes ago`;
}

export function HealthPage() {
  const readiness = useReadiness();
  const liveness = useLiveness();
  const now = useNow(readiness.isSuccess);
  const result = readiness.data;
  const failing = result?.components.filter((component) => !component.ok) ?? [];

  return (
    <Page title="System health" width="wide">
      <PageHeader
        eyebrow="Admin"
        title="System health"
        description="What the assistant needs to answer questions, checked every 30 seconds while this page is open."
        actions={
          <Button
            size="sm"
            disabled={readiness.isFetching}
            icon={
              readiness.isFetching ? (
                <Spinner className="size-4" />
              ) : (
                <RotateCw aria-hidden="true" className="size-4" />
              )
            }
            onClick={() => void readiness.refetch()}
          >
            Check now
          </Button>
        }
      />

      <div className="mt-8 flex flex-col gap-5">
        {readiness.isPending ? (
          <div role="status" className="flex flex-col gap-3">
            <span className="sr-only">Checking the system</span>
            <Skeleton className="h-12" />
            <Skeleton className="h-72" />
          </div>
        ) : readiness.isError && !result ? (
          <Notice
            tone="trouble"
            title="The health check didn’t answer"
            requestId={readiness.error.requestId}
            action={
              <Button size="sm" onClick={() => void readiness.refetch()}>
                Try again
              </Button>
            }
          >
            {readiness.error.code === "network_error"
              ? "The NEXORA API can’t be reached, so none of its parts can be checked. Is the backend running?"
              : readiness.error.message}
          </Notice>
        ) : result ? (
          <>
            {failing.length === 0 ? (
              <Notice
                tone="good"
                title={`All ${result.components.length} components are working`}
              />
            ) : (
              <Notice
                tone="trouble"
                title={`${failing.length === 1 ? "One component needs" : `${failing.length} components need`} attention: ${failing.map((c) => c.label).join(", ")}`}
              >
                {failing.length === 1
                  ? "Questions that rely on it fail until it’s fixed."
                  : "Questions that rely on them fail until they’re fixed."}
              </Notice>
            )}
            {readiness.isError && (
              <Notice tone="attention" title="The latest check didn’t answer">
                {readiness.error.message} Showing the previous check.
              </Notice>
            )}
            <ComponentList components={result.components} />
            {/* Outside the notices: a live region re-read every second
                would talk over everything else. */}
            <p className="text-label text-ink-3">
              Checked{" "}
              <time dateTime={new Date(result.checkedAt).toISOString()}>
                {ago(now - result.checkedAt)}
              </time>
              .
            </p>
          </>
        ) : null}

        {liveness.data?.version && (
          <p className="text-label text-ink-3">
            {liveness.data.service ?? "NEXORA"} {liveness.data.version}
          </p>
        )}
      </div>
    </Page>
  );
}

function ComponentList({ components }: { components: ComponentHealth[] }) {
  return (
    <ul
      aria-label="Components"
      className="divide-y divide-rule rounded-lg border border-rule bg-surface"
    >
      {components.map((component) => (
        <li
          key={component.name}
          className="grid grid-cols-1 gap-x-6 gap-y-2 px-4 py-4 sm:grid-cols-[minmax(0,1fr)_auto_5.5rem] sm:items-center"
        >
          <div className="min-w-0">
            <h2 className="text-ui font-semibold text-ink">{component.label}</h2>
            <p className="text-label text-ink-3">{component.about}</p>
            {component.ok
              ? component.facts.length > 0 && (
                  <p className="mt-1 text-label break-words text-ink-2">
                    {component.facts.join(" · ")}
                  </p>
                )
              : component.reason && (
                  <p className="mt-1 text-label break-words text-trouble">{component.reason}</p>
                )}
          </div>
          <div>
            {component.ok ? (
              <StatusBadge status="good">Working</StatusBadge>
            ) : (
              <StatusBadge status="trouble">Not working</StatusBadge>
            )}
          </div>
          <p className="text-label text-ink-2 tabular-nums sm:text-right">
            {component.latencyMs === null ? "—" : `${component.latencyMs.toLocaleString()} ms`}
            <span className="sr-only"> to answer</span>
          </p>
        </li>
      ))}
    </ul>
  );
}
