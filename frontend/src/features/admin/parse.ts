/**
 * The admin responses the API leaves untyped (health, raw tables),
 * checked on arrival so the screens can trust their shape.
 */

/** The readiness check's components, in the order the screen lists them. */
export const COMPONENTS = {
  database: { label: "Database", about: "PostgreSQL with the ERP data and the app's own tables" },
  pgvector: { label: "Vector store", about: "pgvector, holding the document index" },
  ollama: { label: "Language models", about: "Ollama, running the agents' and the answer models" },
  groq: { label: "Language models (Groq)", about: "Groq, running the agents and hold-to-talk" },
  cohere: { label: "Search models (Cohere)", about: "Cohere, finding and ranking documents" },
  mcp: { label: "MCP server", about: "The tools the agents query the ERP with" },
  rag: { label: "Document search", about: "Retrieval and the reranker" },
  redis: { label: "Shared store", about: "Rate limits and the sign-in throttle" },
} as const;

export type ComponentName = keyof typeof COMPONENTS;

export interface ComponentHealth {
  name: string;
  label: string;
  about: string;
  ok: boolean;
  latencyMs: number | null;
  /** Why it failed, as the server words it. */
  reason: string | null;
  /** What it reported when working: version, chunk count, models… */
  facts: string[];
}

export interface Readiness {
  ready: boolean;
  components: ComponentHealth[];
}

const isRecord = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

const count = (value: unknown, one: string, many: string) =>
  typeof value === "number" ? `${value.toLocaleString()} ${value === 1 ? one : many}` : null;

function factsOf(name: string, info: Record<string, unknown>): string[] {
  const text = (value: unknown) => (typeof value === "string" && value ? value : null);
  const facts: Array<string | null> = [];
  switch (name) {
    case "pgvector":
      facts.push(text(info.version) && `pgvector ${info.version as string}`);
      facts.push(count(info.chunks, "document chunk", "document chunks"));
      break;
    case "ollama":
    case "groq":
    case "cohere":
      if (Array.isArray(info.models)) facts.push(...info.models.map(text));
      break;
    case "mcp":
      facts.push(count(info.tools, "tool", "tools"));
      break;
    case "rag":
      facts.push(text(info.reranker) && `Reranker ${info.reranker as string}`);
      break;
    case "redis":
      facts.push(text(info.mode));
      break;
  }
  return facts.filter((fact): fact is string => Boolean(fact));
}

/** GET /health/ready's body, or null when it isn't one. */
export function parseReadiness(body: unknown): Readiness | null {
  if (!isRecord(body) || !isRecord(body.components)) return null;
  const known = Object.keys(COMPONENTS);
  const names = [
    ...known.filter((name) => name in (body.components as object)),
    ...Object.keys(body.components).filter((name) => !known.includes(name)),
  ];
  const components = names.flatMap((name): ComponentHealth[] => {
    const info = (body.components as Record<string, unknown>)[name];
    if (!isRecord(info)) return [];
    const meta = (COMPONENTS as Record<string, { label: string; about: string }>)[name];
    return [
      {
        name,
        label: meta?.label ?? name,
        about: meta?.about ?? "",
        ok: info.status === "ok",
        latencyMs: typeof info.latency_ms === "number" ? info.latency_ms : null,
        reason: typeof info.reason === "string" ? info.reason : null,
        facts: factsOf(name, info),
      },
    ];
  });
  return { ready: body.status === "ok" && components.every((c) => c.ok), components };
}

// --- Raw tables ---------------------------------------------------------------

export type Cell = string | number | boolean | null;
export type Row = Record<string, Cell>;

export interface TablePage {
  /** In the order the API returned them. */
  columns: string[];
  rows: Row[];
}

/** What the data browser reads: one page of one table. */
export interface TableQuery {
  table: string;
  /** Empty means every column. */
  columns: string[];
  /** Equality filters, as typed: the server converts each value to its
   * column's type. */
  where: Record<string, string>;
  page: number;
  size: number;
}

function cell(value: unknown): Cell {
  if (value === null || value === undefined) return null;
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return value;
  }
  return JSON.stringify(value);
}

/** GET /data/{table}'s body. */
export function parseTablePage(body: unknown): TablePage {
  const data = isRecord(body) && Array.isArray(body.data) ? body.data.filter(isRecord) : [];
  const columns = data.length ? Object.keys(data[0]!) : [];
  const rows = data.map((record) =>
    Object.fromEntries(Object.entries(record).map(([key, value]) => [key, cell(value)])),
  );
  return { columns, rows };
}
