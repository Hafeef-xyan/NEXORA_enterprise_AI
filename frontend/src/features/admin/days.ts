/**
 * Calendar days in the viewer's own time zone, the unit the Usage
 * screen counts in and the audit log can start from.
 *
 * A day is written "2026-12-08", like the URL carries it.
 */

const DAY = /^(\d{4})-(\d{2})-(\d{2})$/;

/** "2026-12-08" for the local day `date` falls on. */
export function dayKey(date: Date): string {
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${date.getFullYear()}-${month}-${day}`;
}

/** Local midnight at the start of a "2026-12-08" day, or null if the
 * text isn't a real day. */
export function parseDay(key: string): Date | null {
  const match = DAY.exec(key);
  if (!match) return null;
  const [year, month, day] = match.slice(1).map(Number) as [number, number, number];
  const date = new Date(year, month - 1, day);
  // Rejects 2026-02-30, which Date would roll into March.
  return date.getMonth() === month - 1 && date.getDate() === day ? date : null;
}

/** Local midnight `days` days before (negative) or after `date`'s day. */
export function addDays(date: Date, days: number): Date {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);
}

/** Local midnight on the Monday of `date`'s week. */
export function startOfWeek(date: Date): Date {
  const sinceMonday = (date.getDay() + 6) % 7;
  return addDays(date, -sinceMonday);
}

/** "Dec 8" */
export function formatDay(date: Date): string {
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

/** "Mon, Dec 8" */
export function formatWeekday(date: Date): string {
  return date.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}

/** "Dec 8, 2026" */
export function formatFullDay(date: Date): string {
  return date.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
