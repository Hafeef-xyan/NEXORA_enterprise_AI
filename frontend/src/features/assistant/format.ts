import { findAgent } from "@/lib/agents";

import type { DocumentSource } from "./stream";
import type { Turn } from "./turn";

/** A finished duration: "0.4 s", "9.8 s", "1 min 05 s". */
export function formatDuration(ms: number): string {
  const seconds = ms / 1000;
  if (seconds < 60) return `${seconds.toFixed(1)} s`;
  const minutes = Math.floor(seconds / 60);
  const rest = Math.floor(seconds % 60);
  return `${minutes} min ${String(rest).padStart(2, "0")} s`;
}

/** A running clock: "00:07", "01:12". */
export function formatClock(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  const minutes = Math.floor(total / 60);
  return `${String(minutes).padStart(2, "0")}:${String(total % 60).padStart(2, "0")}`;
}

export function agentLabel(id: string): string {
  return findAgent(id)?.label ?? id;
}

/** "Sales", "Sales and Inventory", "Sales, Finance and Inventory". */
export function listJoin(items: readonly string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
}

/** How the answer was planned, in words. */
export function planLabel(turn: Turn): string {
  const count = turn.lanes.length;
  switch (turn.strategy) {
    case "single":
      return "Single agent";
    case "parallel":
      return `Parallel plan · ${count} agents`;
    case "sequential":
      return `Sequential plan · ${count} agents`;
    case "none":
      return "Answered without agents";
    default:
      return turn.live ? "Planning" : "No run details";
  }
}

/** Each document page once, in the order cited. */
export function uniqueSources(sources: readonly DocumentSource[] | undefined): DocumentSource[] {
  const seen = new Set<string>();
  const result: DocumentSource[] = [];
  for (const source of sources ?? []) {
    const key = `${source.source_path ?? source.document_name}#${source.page_number ?? ""}`;
    if (seen.has(key)) continue;
    seen.add(key);
    result.push(source);
  }
  return result;
}

/** "Leave Policy" from "Leave_Policy.pdf". */
export function documentTitle(source: DocumentSource): string {
  const name = source.document_name ?? source.source_path?.split("/").at(-1) ?? "Document";
  return name.replace(/\.[a-z0-9]+$/i, "").replace(/[_-]+/g, " ");
}

/** The question's time, for turns asked in this tab: "10:42". */
export function askedTime(turn: Turn): string | null {
  if (turn.askedAt === null) return null;
  return new Intl.DateTimeFormat(undefined, { hour: "2-digit", minute: "2-digit" }).format(
    turn.askedAt,
  );
}
