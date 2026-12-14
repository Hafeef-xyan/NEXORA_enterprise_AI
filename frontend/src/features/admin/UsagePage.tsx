import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { BarChart3, ChevronRight, RotateCw } from "lucide-react";
import { useMemo } from "react";

import { listJoin } from "@/features/assistant/format";
import { AGENTS } from "@/lib/agents";
import {
  Button,
  EmptyState,
  Notice,
  Page,
  PageHeader,
  SegmentedControl,
  Skeleton,
  Spinner,
  TBody,
  THead,
  Table,
  Td,
  Th,
  Tr,
} from "@/ui";
import {
  BarList,
  ChartCard,
  ChartTooltip,
  ColumnChart,
  Meter,
  StatTile,
  type BarRow,
} from "@/ui/charts";

import { formatTimeOfDay } from "./audit";
import { dayKey, formatDay, formatFullDay } from "./days";
import { useUsageSource } from "./queries";
import {
  DEFAULT_RANGE,
  MAX_EVENTS,
  RANGES,
  formatDuration,
  formatShare,
  summarizeUsage,
  usageSearch,
  type Durations,
  type RangeKey,
  type Usage,
} from "./usage";

const linkClass =
  "font-medium text-brand underline-offset-2 hover:underline focus-visible:underline";

function plural(count: number, one: string, many = `${one}s`): string {
  return `${count.toLocaleString()} ${count === 1 ? one : many}`;
}

export function UsagePage() {
  const search = usageSearch.parse(useRouterState({ select: (state) => state.location.search }));
  const navigate = useNavigate();
  const range = search.range ?? DEFAULT_RANGE;
  const query = useUsageSource(range);

  const data = query.data;
  const usage = useMemo(
    () => (data ? summarizeUsage(data.range, data.source, data.readAt) : null),
    [data],
  );
  // Figures for another range stay on screen, faded, until these arrive.
  const stale = data !== undefined && data.range !== range;

  return (
    <Page title="Usage" width="wide">
      <PageHeader
        eyebrow="Admin"
        title="Usage"
        description="Chat turns, answer times and ratings, counted in your browser from the audit log."
        actions={
          <Button
            size="sm"
            icon={
              query.isFetching && !stale ? (
                <Spinner className="size-4" />
              ) : (
                <RotateCw aria-hidden="true" className="size-4" />
              )
            }
            onClick={() => void query.refetch()}
          >
            Refresh
          </Button>
        }
      />

      <div className="mt-8 flex flex-wrap items-center gap-x-4 gap-y-2">
        <SegmentedControl
          label="Range"
          value={range}
          onChange={(value: RangeKey) =>
            void navigate({
              to: "/admin/usage",
              search: value === DEFAULT_RANGE ? {} : { range: value },
            })
          }
          options={(Object.keys(RANGES) as RangeKey[]).map((key) => ({
            value: key,
            label: RANGES[key].label,
          }))}
        />
        {usage && data && (
          <p className="text-label text-ink-3">
            {formatDay(usage.start)} to {formatFullDay(usage.end)} · counted at{" "}
            {formatTimeOfDay(data.readAt.toISOString())}
          </p>
        )}
      </div>

      <div className="mt-6">
        {usage ? (
          <UsageView usage={usage} dimmed={stale} />
        ) : query.isError ? (
          <Notice
            tone="trouble"
            title="Usage didn’t load"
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
          <UsageLoading />
        )}
      </div>
    </Page>
  );
}

function UsageLoading() {
  return (
    <div role="status" className="flex flex-col gap-4">
      <span className="sr-only">Counting usage from the audit log…</span>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[0, 1, 2, 3].map((index) => (
          <Skeleton key={index} className="h-24 rounded-lg" />
        ))}
      </div>
      <Skeleton className="h-80 rounded-lg" />
    </div>
  );
}

function UsageView({ usage, dimmed }: { usage: Usage; dimmed: boolean }) {
  const quiet =
    usage.turns === 0 && usage.helpful + usage.notHelpful + usage.denials + usage.injections === 0;

  return (
    <div className="flex flex-col gap-4">
      {usage.partial.length > 0 && (
        <Notice tone="attention" title="Part of this range wasn’t counted">
          Only the latest {MAX_EVENTS.toLocaleString()} {partialNames(usage.partial)} were read, so
          the earliest days count fewer than they had. Pick a shorter range for exact figures.
        </Notice>
      )}

      {quiet ? (
        <EmptyState
          className="rounded-lg border border-dashed border-rule-strong"
          icon={<BarChart3 aria-hidden="true" />}
          title="No chat turns in this range"
          description="Pick a longer range, or come back once people have asked the assistant something."
        />
      ) : (
        <>
          <Headline usage={usage} />
          <TurnsChart usage={usage} dimmed={dimmed} />
          <div className="grid gap-4 lg:grid-cols-2">
            <AgentsChart usage={usage} dimmed={dimmed} />
            <TimeChart usage={usage} dimmed={dimmed} />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <RolesChart usage={usage} dimmed={dimmed} />
            <NeedsALook usage={usage} />
          </div>
        </>
      )}
    </div>
  );
}

function partialNames(partial: Usage["partial"]): string {
  const names = {
    chat: "chat turns",
    denials: "access denials",
    injections: "suspected prompt injections",
    ratings: "ratings",
  };
  return listJoin(partial.map((kind) => names[kind]));
}

function Headline({ usage }: { usage: Usage }) {
  const problems = usage.failed + usage.refused;
  const rated = usage.helpful + usage.notHelpful;
  const days = Math.round((usage.end.getTime() - usage.start.getTime()) / 86_400_000) + 1;

  return (
    <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      <StatTile
        label="Chat turns"
        value={usage.turns.toLocaleString()}
        detail={`${(usage.turns / days).toFixed(1)} a day on average`}
      />
      <StatTile
        label="Failed or refused"
        value={problems.toLocaleString()}
        detail={
          usage.turns === 0
            ? "No turns to count"
            : `${formatShare(problems, usage.turns)} of turns · ${usage.failed} failed, ${usage.refused} refused`
        }
      />
      <StatTile
        label="Median answer time"
        value={usage.time ? formatDuration(usage.time.medianMs) : "—"}
        detail={usage.time ? `90% within ${formatDuration(usage.time.p90Ms)}` : "No timed turns"}
      />
      <StatTile
        label="Rated helpful"
        value={rated === 0 ? "—" : formatShare(usage.helpful, rated)}
        detail={
          rated === 0
            ? "No ratings in this range"
            : `${usage.helpful} of ${plural(rated, "rating")}`
        }
      >
        {rated > 0 && (
          <Meter
            value={usage.helpful / rated}
            label="Share of ratings that were helpful"
            fillClass="bg-good"
            trackClass="bg-good-soft"
          />
        )}
      </StatTile>
    </dl>
  );
}

function agentsUsed(runs: Record<string, number>): string {
  const used = AGENTS.filter((agent) => runs[agent.id]! > 0).map(
    (agent) => `${agent.label} ${runs[agent.id]}`,
  );
  return used.length ? used.join(" · ") : "No agent ran";
}

function TurnsChart({ usage, dimmed }: { usage: Usage; dimmed: boolean }) {
  const unit = usage.bucket === "week" ? "week" : "day";
  const busiest = usage.periods.reduce((top, period) => (period.turns > top.turns ? period : top));
  const problems = usage.failed + usage.refused;

  return (
    <ChartCard
      title={`Turns per ${unit}`}
      finding={
        <>
          Busiest {unit}: {busiest.longLabel}, {plural(busiest.turns, "turn")}.
          {problems > 0 && ` ${plural(problems, "turn")} failed or were refused in this range.`}
        </>
      }
      legend={[
        { label: "Answered", swatchClass: "bg-viz-neutral" },
        { label: "Failed or refused", swatchClass: "bg-trouble" },
      ]}
      dimmed={dimmed}
      chart={
        <ColumnChart
          label={`Chat turns per ${unit}, answered and failed or refused`}
          series={[
            { key: "answered", label: "Answered", fillClass: "fill-viz-neutral" },
            { key: "problems", label: "Failed or refused", fillClass: "fill-trouble" },
          ]}
          columns={usage.periods.map((period) => ({
            key: period.key,
            label: usage.bucket === "week" ? formatDay(period.start) : period.label,
            values: [period.answered, period.problems],
          }))}
          tooltip={(index) => {
            const period = usage.periods[index]!;
            return (
              <ChartTooltip
                title={period.longLabel}
                rows={[
                  { label: "turns", value: period.turns.toLocaleString() },
                  { label: "answered", value: String(period.answered), keyClass: "bg-viz-neutral" },
                  {
                    label: "failed or refused",
                    value: String(period.problems),
                    keyClass: "bg-trouble",
                  },
                ]}
                footer={agentsUsed(period.agentRuns)}
              />
            );
          }}
          describe={(index) => {
            const period = usage.periods[index]!;
            return `${period.longLabel}: ${plural(period.turns, "turn")}, ${period.answered} answered, ${period.problems} failed or refused. ${agentsUsed(period.agentRuns)}.`;
          }}
        />
      }
      table={
        <Table density="compact" caption={`Chat turns per ${unit}`}>
          <THead>
            <Tr>
              <Th>{unit === "week" ? "Week" : "Day"}</Th>
              <Th numeric>Turns</Th>
              <Th numeric>Answered</Th>
              <Th numeric>Failed or refused</Th>
              {AGENTS.map((agent) => (
                <Th key={agent.id} numeric>
                  {agent.label}
                </Th>
              ))}
            </Tr>
          </THead>
          <TBody>
            {usage.periods.map((period) => (
              <Tr key={period.key}>
                <Td>{period.longLabel}</Td>
                <Td numeric>{period.turns}</Td>
                <Td numeric>{period.answered}</Td>
                <Td numeric>{period.problems}</Td>
                {AGENTS.map((agent) => (
                  <Td key={agent.id} numeric>
                    {period.agentRuns[agent.id]}
                  </Td>
                ))}
              </Tr>
            ))}
          </TBody>
        </Table>
      }
    />
  );
}

function AgentsChart({ usage, dimmed }: { usage: Usage; dimmed: boolean }) {
  const top = usage.agents.reduce((best, agent) => (agent.runs > best.runs ? agent : best));
  const rows: BarRow[] = usage.agents.map((agent) => {
    const dot = AGENTS.find((item) => item.id === agent.id)!.dotClass;
    return {
      key: agent.id,
      label: agent.label,
      value: agent.runs,
      valueLabel: agent.runs.toLocaleString(),
      barClass: dot,
      description: `${agent.label}: in ${plural(agent.runs, "turn")}, ${formatShare(agent.runs, usage.turns)} of turns, ${agent.failedRuns} failed.`,
      tooltip: (
        <ChartTooltip
          title={agent.label}
          rows={[
            { label: "turns asked", value: agent.runs.toLocaleString(), keyClass: dot },
            { label: "of all turns", value: formatShare(agent.runs, usage.turns) },
            { label: "failed", value: String(agent.failedRuns) },
          ]}
        />
      ),
    };
  });

  return (
    <ChartCard
      title="Agents"
      finding={
        top.runs === 0 ? (
          "No agent ran in this range."
        ) : (
          <>
            {top.label} answered most: in {plural(top.runs, "turn")} of {usage.turns}.
            {usage.multiAgent.turns > 0 &&
              ` ${plural(usage.multiAgent.turns, "turn")} asked two or more agents.`}
            {usage.noAgent > 0 && ` ${plural(usage.noAgent, "turn")} ran none.`}
          </>
        )
      }
      dimmed={dimmed}
      chart={<BarList label="Turns each agent answered in" rows={rows} />}
      table={
        <Table density="compact" caption="Turns each agent answered in">
          <THead>
            <Tr>
              <Th>Agent</Th>
              <Th numeric>Turns</Th>
              <Th numeric>Of all turns</Th>
              <Th numeric>Failed</Th>
            </Tr>
          </THead>
          <TBody>
            {usage.agents.map((agent) => (
              <Tr key={agent.id}>
                <Td>{agent.label}</Td>
                <Td numeric>{agent.runs}</Td>
                <Td numeric>{formatShare(agent.runs, usage.turns)}</Td>
                <Td numeric>{agent.failedRuns}</Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      }
    />
  );
}

function timeRows(time: Durations | null): { label: string; value: string }[] {
  if (!time) return [{ label: "timed turns", value: "0" }];
  return [
    { label: "median", value: formatDuration(time.medianMs) },
    { label: "90% within", value: formatDuration(time.p90Ms) },
    { label: "slowest", value: formatDuration(time.slowestMs) },
    { label: "timed turns", value: time.count.toLocaleString() },
  ];
}

function TimeChart({ usage, dimmed }: { usage: Usage; dimmed: boolean }) {
  const groups = [
    ...usage.agents.map((agent) => ({
      key: agent.id,
      label: agent.label,
      time: agent.time,
      barClass: AGENTS.find((item) => item.id === agent.id)!.dotClass,
    })),
    {
      key: "multi",
      label: "Two or more",
      time: usage.multiAgent.time,
      barClass: "bg-viz-neutral",
    },
  ];
  const slowest = groups
    .filter((group) => group.time)
    .reduce<(typeof groups)[number] | null>(
      (worst, group) =>
        worst === null || group.time!.medianMs > worst.time!.medianMs ? group : worst,
      null,
    );

  const rows: BarRow[] = groups.map((group) => ({
    key: group.key,
    label: group.label,
    value: group.time?.medianMs ?? 0,
    valueLabel: group.time ? formatDuration(group.time.medianMs) : "—",
    barClass: group.barClass,
    description: group.time
      ? `${group.label}: median ${formatDuration(group.time.medianMs)}, 90% within ${formatDuration(group.time.p90Ms)}, slowest ${formatDuration(group.time.slowestMs)}, over ${plural(group.time.count, "turn")}.`
      : `${group.label}: no timed turns.`,
    tooltip: <ChartTooltip title={group.label} rows={timeRows(group.time)} />,
  }));

  return (
    <ChartCard
      title="Median answer time"
      finding={
        slowest ? (
          <>
            {slowest.key === "multi" ? "Turns with two or more agents" : `${slowest.label} turns`}{" "}
            take longest, at {formatDuration(slowest.time!.medianMs)}. Each agent is timed on the
            turns it answered alone.
          </>
        ) : (
          "No timed turns in this range."
        )
      }
      dimmed={dimmed}
      chart={<BarList label="Median answer time by agent" rows={rows} />}
      table={
        <Table density="compact" caption="Answer time by agent">
          <THead>
            <Tr>
              <Th>Agent</Th>
              <Th numeric>Timed turns</Th>
              <Th numeric>Median</Th>
              <Th numeric>90% within</Th>
              <Th numeric>Slowest</Th>
            </Tr>
          </THead>
          <TBody>
            {groups.map((group) => (
              <Tr key={group.key}>
                <Td>{group.label}</Td>
                <Td numeric>{group.time?.count ?? 0}</Td>
                <Td numeric>{group.time ? formatDuration(group.time.medianMs) : "—"}</Td>
                <Td numeric>{group.time ? formatDuration(group.time.p90Ms) : "—"}</Td>
                <Td numeric>{group.time ? formatDuration(group.time.slowestMs) : "—"}</Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      }
    />
  );
}

function RolesChart({ usage, dimmed }: { usage: Usage; dimmed: boolean }) {
  const [top] = usage.roles;
  const rows: BarRow[] = usage.roles.map((role) => ({
    key: role.role,
    label: role.label,
    value: role.turns,
    valueLabel: role.turns.toLocaleString(),
    barClass: "bg-viz-neutral",
    description: `${role.label}: ${plural(role.turns, "turn")}, ${formatShare(role.turns, usage.turns)} of all.`,
    tooltip: (
      <ChartTooltip
        title={role.label}
        rows={[
          { label: "turns", value: role.turns.toLocaleString() },
          { label: "of all turns", value: formatShare(role.turns, usage.turns) },
        ]}
      />
    ),
  }));

  return (
    <ChartCard
      title="Who asks"
      finding={
        top
          ? `${top.label} asked ${formatShare(top.turns, usage.turns)} of turns.`
          : "Nobody asked anything in this range."
      }
      dimmed={dimmed}
      chart={<BarList label="Chat turns by role" rows={rows} />}
      table={
        <Table density="compact" caption="Chat turns by role">
          <THead>
            <Tr>
              <Th>Role</Th>
              <Th numeric>Turns</Th>
              <Th numeric>Of all turns</Th>
            </Tr>
          </THead>
          <TBody>
            {usage.roles.map((role) => (
              <Tr key={role.role}>
                <Td>{role.label}</Td>
                <Td numeric>{role.turns}</Td>
                <Td numeric>{formatShare(role.turns, usage.turns)}</Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      }
    />
  );
}

function NeedsALook({ usage }: { usage: Usage }) {
  const since = dayKey(usage.start);
  const audit = (search: Record<string, string>) => ({
    to: "/admin/audit",
    search: { ...search, since },
  });
  const items = [
    {
      count: usage.failed,
      label: "Failed turns",
      hint: "An agent or the answer step errored",
      link: audit({ action: "chat", status: "failure" }),
    },
    {
      count: usage.refused,
      label: "Refused turns",
      hint: "Asked an agent outside the user’s role",
      link: audit({ action: "chat", status: "denied" }),
    },
    {
      count: usage.denials,
      label: "Access denials",
      hint: "Agents and pages a role may not use",
      link: audit({ action: "access_denied" }),
    },
    {
      count: usage.injections,
      label: "Suspected prompt injections",
      hint: "Questions that tried to override instructions",
      link: audit({ action: "prompt_injection_suspected" }),
    },
    {
      count: usage.notHelpful,
      label: "Not-helpful ratings",
      hint: "Candidates for the eval datasets",
      link: { to: "/admin/feedback", search: {} },
    },
  ];

  return (
    <section
      aria-labelledby="needs-a-look"
      className="flex min-w-0 flex-col rounded-lg border border-rule bg-surface p-5"
    >
      <h2 id="needs-a-look" className="text-lead font-semibold text-ink">
        Needs a look
      </h2>
      <p className="mt-1 text-ui text-ink-2">Counts for this range; each opens its events.</p>
      <ul className="mt-3 flex flex-col divide-y divide-rule">
        {items.map((item) => (
          <li key={item.label} className="flex items-center gap-3 py-2.5">
            <span
              className={
                item.count > 0
                  ? "w-10 shrink-0 text-right text-lead font-semibold tabular-nums text-ink"
                  : "w-10 shrink-0 text-right text-lead tabular-nums text-ink-3"
              }
            >
              {item.count.toLocaleString()}
            </span>
            <span className="flex min-w-0 flex-1 flex-col">
              <span className="text-ui text-ink">{item.label}</span>
              <span className="text-label text-ink-3">{item.hint}</span>
            </span>
            {item.count > 0 && (
              <Link
                to={item.link.to}
                search={item.link.search}
                aria-label={`Open ${item.label.toLowerCase()}`}
                className={linkClass}
              >
                Open
                <ChevronRight aria-hidden="true" className="inline size-3.5" />
              </Link>
            )}
          </li>
        ))}
        {usage.slowest && (
          <li className="flex items-center gap-3 py-2.5">
            <span className="w-10 shrink-0" aria-hidden="true" />
            <span className="flex min-w-0 flex-1 flex-col">
              <span className="text-ui text-ink">Slowest answer</span>
              <span className="text-label text-ink-3">
                {formatDuration((usage.slowest.detail as { duration_ms: number }).duration_ms)}, by{" "}
                {usage.slowest.username ?? "an unknown user"}
              </span>
            </span>
            <Link
              to="/admin/audit"
              search={{ resource: usage.slowest.resource ?? undefined, event: usage.slowest.id }}
              aria-label="Open the slowest answer"
              className={linkClass}
            >
              Open
              <ChevronRight aria-hidden="true" className="inline size-3.5" />
            </Link>
          </li>
        )}
      </ul>
    </section>
  );
}
