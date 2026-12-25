/**
 * What Dottie keeps watch for, in words. The server finds the records by
 * fixed rules, limited to the person's areas and branches; the sentences
 * are fixed here. No model is involved.
 */
import { keepPreviousData, queryOptions, useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useUser } from "@/features/auth/useSession";
import { count, formatDate, inrShort } from "@/features/insights/insights";
import { api, unwrap, type Schema } from "@/lib/api/client";

import { useWatch, type Watch } from "./watch";

export type Alerts = Schema<"Alerts">;
export type Alert = Schema<"Alert">;
export type AlertRecord = Schema<"AlertRecord">;
export type AlertRule = Alert["rule"];

/** Asked again while the app is open and in view, never in the
 * background. */
const CHECK_EVERY_MS = 30 * 60_000;

const alertsQuery = (lowStock: number) =>
  queryOptions({
    queryKey: ["insights", "alerts", lowStock],
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/v1/insights/alerts", {
          params: { query: { low_stock_units: lowStock } },
          signal,
        }),
      ),
    staleTime: CHECK_EVERY_MS,
    refetchInterval: CHECK_EVERY_MS,
    placeholderData: keepPreviousData,
  });

/** Whether an alert has a record this person hasn't seen. */
export function isNew(alert: Alert, seen: Watch["seen"]): boolean {
  const known = new Set(seen[alert.rule]);
  return alert.ids.some((id) => !known.has(id));
}

/** The alerts as this person set them up. */
export function useAlerts() {
  const user = useUser();
  const watch = useWatch(user.user_id);
  const query = useQuery(alertsQuery(watch.lowStock));
  const [opened] = useState(() => Date.now());
  // A put-off alert comes back at the first check after its time.
  const now = Math.max(opened, query.dataUpdatedAt);

  const watched = (query.data?.alerts ?? []).filter((alert) => !watch.off.includes(alert.rule));
  const isSnoozed = (alert: Alert) => (watch.snoozed[alert.rule] ?? 0) > now;
  const active = watched.filter((alert) => !isSnoozed(alert));
  return {
    query,
    watch,
    active,
    snoozed: watched.filter(isSnoozed),
    fresh: active.filter((alert) => isNew(alert, watch.seen)),
  };
}

/** The rules, as things to switch on and off. */
export const RULES: Record<AlertRule, { name: string; about: string }> = {
  low_stock: { name: "Low stock", about: "A product is running low in a warehouse." },
  production_late: {
    name: "Late production",
    about: "A production order is past its end date and not finished.",
  },
  orders_waiting: {
    name: "Orders waiting",
    about: "A sales order is still pending one to two weeks after it was placed.",
  },
  invoices_overdue: {
    name: "Overdue invoices",
    about: "A customer’s invoice passed its due date in the last week, not fully paid.",
  },
  bills_due: {
    name: "Bills due",
    about: "A bill the company owes is due within a week, not fully paid.",
  },
};

/** The alert in one sentence. */
export function headline(alert: Alert, lowStock: number): string {
  const n = count(alert.count);
  const one = alert.count === 1;
  const owed = inrShort(alert.amount ?? 0);
  switch (alert.rule) {
    case "low_stock":
      return `${n} warehouse ${one ? "item has" : "items have"} fewer than ${lowStock} units left.`;
    case "production_late":
      return `${n} production ${one ? "order is" : "orders are"} past the end date and not finished.`;
    case "orders_waiting":
      return `${n} ${one ? "order" : "orders"} placed one to two weeks ago ${one ? "is" : "are"} still pending, worth ${owed}.`;
    case "invoices_overdue":
      return `${n} ${one ? "invoice" : "invoices"} became overdue in the last week, with ${owed} still to come in.`;
    case "bills_due":
      return `${n} ${one ? "bill is" : "bills are"} due within a week, with ${owed} still to pay.`;
  }
}

/** One record: what it is, and what about it. */
export function describe(rule: AlertRule, record: AlertRecord): [name: string, detail: string] {
  const day = record.day ? formatDate(record.day) : "";
  const amount = inrShort(record.amount ?? 0);
  switch (rule) {
    case "low_stock": {
      const units = `${count(record.quantity ?? 0)} left`;
      const days = record.days_left;
      return [
        record.name ?? "",
        days === null || days === undefined
          ? `${units}, none sold in the last 30 days`
          : `${units}, about ${count(days)} ${days === 1 ? "day" : "days"} at the current pace`,
      ];
    }
    case "production_late":
      return [`${record.name ?? ""} (order ${record.id})`, `due to finish ${day}`];
    case "orders_waiting":
      return [`Order ${record.id}`, `${amount}, placed ${day}`];
    case "invoices_overdue":
      return [`Invoice ${record.id}`, `${amount} unpaid, was due ${day}`];
    case "bills_due":
      return [`Bill ${record.id}`, `${amount} unpaid, due ${day}`];
  }
}
