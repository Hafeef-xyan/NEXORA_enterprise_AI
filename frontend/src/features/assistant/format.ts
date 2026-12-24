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
    case "denied":
      return "Not available for your role";
    case "small_talk":
    case "none":
      return "Answered without agents";
    default:
      return turn.live ? "Planning" : "No run details";
  }
}

/** Each document page once, in the order cited, with every "Source N"
 * number that points to it. */
export function uniqueSources(sources: readonly DocumentSource[] | undefined): DocumentSource[] {
  const pages = new Map<string, DocumentSource>();
  for (const source of sources ?? []) {
    const key = `${source.source_path ?? source.document_name}#${source.page_number ?? ""}`;
    // Streamed answers aren't validated: an older server sends no passages.
    const passages = source.passages ?? [];
    const seen = pages.get(key);
    pages.set(
      key,
      seen ? { ...seen, passages: [...seen.passages, ...passages] } : { ...source, passages },
    );
  }
  return [...pages.values()];
}

/** How the answer cites a source: "Source 2", "Sources 1 and 3",
 * "Sources 1, 3 and 4". Empty when the numbers aren't known (answers
 * saved before they were recorded). */
export function sourceNumbersLabel(passages: readonly number[] | undefined): string {
  const numbers = [...new Set(passages ?? [])].sort((a, b) => a - b).map(String);
  if (numbers.length === 0) return "";
  return `${numbers.length === 1 ? "Source" : "Sources"} ${listJoin(numbers)}`;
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
