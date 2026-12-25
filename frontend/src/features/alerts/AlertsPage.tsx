import { BellOff, CalendarRange, MapPin } from "lucide-react";
import { useEffect, useId, useState } from "react";

import { useUser } from "@/features/auth/useSession";
import { DottieGreeter } from "@/features/dottie/DottieSpots";
import { coverageText, formatDate } from "@/features/insights/insights";
import { findAgent } from "@/lib/agents";
import { cx } from "@/lib/cx";
import {
  Badge,
  Button,
  Menu,
  MenuContent,
  MenuItem,
  MenuTrigger,
  Notice,
  Page,
  PageHeader,
  Select,
  Skeleton,
} from "@/ui";

import { describe, headline, isNew, RULES, useAlerts, type Alert, type AlertRule } from "./alerts";
import { changeWatch, LOW_STOCK_LEVELS } from "./watch";

/** The start of a day, `days` from now: alerts come back in the morning. */
function morning(days: number): number {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return date.setHours(0, 0, 0, 0);
}

/** Everything Dottie noticed, and what she watches. */
export function AlertsPage() {
  const user = useUser();
  const { query, watch, active, snoozed, fresh } = useAlerts();
  // Marked as new until the person leaves, though the count in the menu
  // goes at once.
  const [seenBefore] = useState(watch.seen);
  const data = query.data;

  useEffect(() => {
    if (fresh.length === 0 || query.isPlaceholderData) return;
    changeWatch(user.user_id, ({ seen }) => ({
      seen: { ...seen, ...Object.fromEntries(fresh.map((alert) => [alert.rule, alert.ids])) },
    }));
  }, [fresh, query.isPlaceholderData, user.user_id]);

  const snooze = (rule: AlertRule, until: number) =>
    changeWatch(user.user_id, ({ snoozed: now }) => ({ snoozed: { ...now, [rule]: until } }));

  return (
    <Page title="Alerts">
      <div className="flex items-end justify-between gap-4">
        <div className="min-w-0 flex-1">
          <PageHeader
            eyebrow="Workspace"
            title="Alerts"
            description="Records that may need someone’s attention, in the areas your role covers. Checked every half hour while NEXORA is open."
          />
        </div>
        <DottieGreeter mood={active.length > 0 ? "noticed" : "hello"} />
      </div>

      {data ? (
        <>
          <p className="mt-8 flex flex-wrap items-center gap-x-4 gap-y-1 text-label text-ink-3">
            <span className="inline-flex items-center gap-1.5">
              <CalendarRange aria-hidden="true" className="size-4" />
              As of {formatDate(data.as_of)}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <MapPin aria-hidden="true" className="size-4" />
              {coverageText(data.branches_covered)}
            </span>
          </p>
          {!data.up_to_date && (
            <p className="mt-1.5 text-label text-ink-2">
              The records end on {formatDate(data.as_of)}, so that is treated as today.
            </p>
          )}

          {active.length > 0 ? (
            <div className="mt-5 border-t border-rule">
              {active.map((alert) => (
                <AlertView
                  key={alert.rule}
                  alert={alert}
                  lowStock={data.low_stock_units}
                  fresh={isNew(alert, seenBefore)}
                  onSnooze={(until) => snooze(alert.rule, until)}
                />
              ))}
            </div>
          ) : (
            <p className="mt-5 border-y border-rule py-8 text-body text-ink-2">
              Nothing needs your attention{snoozed.length > 0 && " apart from what you put off"}.
            </p>
          )}

          {snoozed.length > 0 && (
            <section aria-label="Put off" className="mt-6">
              <h2 className="font-sans text-ui font-semibold text-ink">Put off</h2>
              <ul className="mt-2 flex flex-col gap-1.5">
                {snoozed.map(({ rule }) => (
                  <li key={rule} className="flex flex-wrap items-center gap-x-3 text-ui text-ink-2">
                    {RULES[rule].name}, until{" "}
                    {new Date(watch.snoozed[rule]!).toLocaleDateString(undefined, {
                      weekday: "long",
                      month: "short",
                      day: "numeric",
                    })}
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={`Show ${RULES[rule].name} now`}
                      onClick={() => snooze(rule, 0)}
                    >
                      Show now
                    </Button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <WatchSettings rules={data.rules} />
        </>
      ) : query.isError ? (
        <Notice
          tone="trouble"
          className="mt-8"
          title="The alerts didn’t load"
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
          <span className="sr-only">Loading the alerts</span>
          <Skeleton className="h-6 w-64" />
          <Skeleton className="h-28" />
          <Skeleton className="h-28" />
        </div>
      )}
    </Page>
  );
}

function AlertView({
  alert,
  lowStock,
  fresh,
  onSnooze,
}: {
  alert: Alert;
  lowStock: number;
  fresh: boolean;
  onSnooze: (until: number) => void;
}) {
  const headingId = useId();
  const more = alert.count - alert.records.length;
  const { name } = RULES[alert.rule];
  return (
    <section aria-labelledby={headingId} className="border-b border-rule py-5">
      <div className="flex items-start justify-between gap-4">
        <div className="min-w-0">
          <h2
            id={headingId}
            className="flex flex-wrap items-center gap-2 font-sans text-ui font-semibold text-ink"
          >
            <span
              aria-hidden="true"
              className={cx("size-2 rounded-full", findAgent(alert.area)?.dotClass)}
            />
            {name}
            {fresh && <Badge tone="attention">New</Badge>}
          </h2>
          <p className="mt-1.5 text-body text-ink">{headline(alert, lowStock)}</p>
        </div>
        <Menu>
          <MenuTrigger asChild>
            <Button
              size="sm"
              aria-label={`Put off ${name}`}
              icon={<BellOff aria-hidden="true" className="size-4" />}
            >
              Put off
            </Button>
          </MenuTrigger>
          <MenuContent align="end">
            <MenuItem onSelect={() => onSnooze(morning(1))}>Until tomorrow</MenuItem>
            <MenuItem onSelect={() => onSnooze(morning(7))}>For a week</MenuItem>
          </MenuContent>
        </Menu>
      </div>
      <ul className="mt-3 flex flex-col gap-2">
        {alert.records.map((record) => {
          const [what, detail] = describe(alert.rule, record);
          return (
            <li key={record.id} className="text-ui text-ink-2">
              <span className="font-medium text-ink">{what}</span>, {record.branch}: {detail}
            </li>
          );
        })}
      </ul>
      {more > 0 && <p className="mt-2 text-label text-ink-3">And {more} more.</p>}
    </section>
  );
}

function WatchSettings({ rules }: { rules: readonly AlertRule[] }) {
  const { user_id } = useUser();
  const { watch } = useAlerts();
  const headingId = useId();
  return (
    <section aria-labelledby={headingId} className="mt-12">
      <h2 id={headingId} className="text-title font-semibold text-ink">
        What to watch
      </h2>
      <p className="mt-1.5 text-ui text-ink-2">Saved in this browser, for you only.</p>
      <ul className="mt-4 flex flex-col gap-4">
        {rules.map((rule) => (
          <li key={rule}>
            <label className="flex items-start gap-3">
              <input
                type="checkbox"
                className="mt-1 size-4 shrink-0 accent-brand"
                checked={!watch.off.includes(rule)}
                onChange={(event) => {
                  const on = event.target.checked;
                  changeWatch(user_id, ({ off }) => ({
                    off: on ? off.filter((entry) => entry !== rule) : [...off, rule],
                  }));
                }}
              />
              <span>
                <span className="block text-ui font-medium text-ink">{RULES[rule].name}</span>
                <span className="block text-label text-ink-3">{RULES[rule].about}</span>
              </span>
            </label>
            {rule === "low_stock" && !watch.off.includes(rule) && (
              <Select
                aria-label="Low stock means"
                className="mt-2 ml-7 w-52"
                value={watch.lowStock}
                onChange={(event) => {
                  const lowStock = Number(event.target.value);
                  changeWatch(user_id, () => ({ lowStock }));
                }}
              >
                {LOW_STOCK_LEVELS.map((level) => (
                  <option key={level} value={level}>
                    Fewer than {level} units
                  </option>
                ))}
              </Select>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
