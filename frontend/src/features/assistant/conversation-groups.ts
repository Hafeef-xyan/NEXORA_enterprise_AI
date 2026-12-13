export interface Dated {
  updated_at: string;
}

export interface DayGroup<T> {
  label: string;
  items: T[];
}

function startOfDay(date: Date): number {
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
}

const DAY = 24 * 60 * 60 * 1000;

/**
 * Conversations grouped by when they were last active, in the person's
 * own time zone: Today, Yesterday, Previous 7 days, then by month
 * ("November 2026"). Keeps the order it is given (newest first).
 */
export function groupByDay<T extends Dated>(
  items: readonly T[],
  now: Date = new Date(),
): DayGroup<T>[] {
  const today = startOfDay(now);
  const groups: DayGroup<T>[] = [];
  const month = new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric" });

  for (const item of items) {
    const updated = new Date(item.updated_at);
    const day = startOfDay(updated);
    const label =
      day >= today
        ? "Today"
        : day >= today - DAY
          ? "Yesterday"
          : day >= today - 7 * DAY
            ? "Previous 7 days"
            : month.format(updated);

    const last = groups.at(-1);
    if (last?.label === label) last.items.push(item);
    else groups.push({ label, items: [item] });
  }

  return groups;
}
