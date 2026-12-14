import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { ChevronLeft, ChevronRight, Columns3, Database, Plus, X } from "lucide-react";
import { useId, useState, type FormEvent } from "react";
import { z } from "zod";

import { cx } from "@/lib/cx";
import {
  Button,
  EmptyState,
  Field,
  Input,
  Notice,
  Page,
  PageHeader,
  Select,
  Skeleton,
  Spinner,
  TBody,
  THead,
  Table,
  Td,
  Th,
  Tr,
} from "@/ui";

import type { Cell, TableQuery } from "./parse";
import { useTableColumns, useTableRows, useTables } from "./queries";

const PAGE_SIZES = [25, 50, 100] as const;
type PageSize = (typeof PAGE_SIZES)[number];

/** The browser's query string: a shareable view of one table. */
const dataSearch = z.object({
  table: z.string().min(1).optional().catch(undefined),
  /** Columns shown; absent means all. */
  cols: z.array(z.string()).min(1).optional().catch(undefined),
  /** Equality filters, column to value. */
  where: z
    .record(z.string(), z.union([z.string(), z.number(), z.boolean()]).transform(String))
    .optional()
    .catch(undefined),
  page: z.coerce.number().int().min(0).optional().catch(undefined),
  size: z.coerce
    .number()
    .refine((value): value is PageSize => (PAGE_SIZES as readonly number[]).includes(value))
    .optional()
    .catch(undefined),
});
type DataSearch = z.infer<typeof dataSearch>;

function compact(search: DataSearch): DataSearch {
  return Object.fromEntries(
    Object.entries(search).filter(
      ([, value]) =>
        value !== undefined &&
        !(Array.isArray(value) && value.length === 0) &&
        !(typeof value === "object" && !Array.isArray(value) && Object.keys(value).length === 0),
    ),
  ) as DataSearch;
}

export function DataBrowserPage() {
  const search = dataSearch.parse(useRouterState({ select: (state) => state.location.search }));
  const navigate = useNavigate();
  const tables = useTables();

  function update(changes: Partial<DataSearch>) {
    void navigate({ to: "/admin/data", search: compact({ ...search, ...changes }) });
  }

  return (
    <Page title="Data browser" width="wide">
      <PageHeader
        eyebrow="Admin"
        title="Data browser"
        description="The ERP tables as stored, without masking. For checking what an answer was based on."
      />

      <Notice tone="info" className="mt-6" title="Every read is recorded">
        Each page you open here is written to the audit log under your name, with the columns and
        filters you used.
      </Notice>

      <div className="mt-6 grid gap-6 lg:grid-cols-[14rem_minmax(0,1fr)]">
        <TableList
          tables={tables.data}
          error={tables.error?.message ?? null}
          current={search.table}
        />
        <div className="min-w-0">
          {search.table ? (
            <TableView key={search.table} table={search.table} search={search} onChange={update} />
          ) : (
            <EmptyState
              className="rounded-lg border border-dashed border-rule-strong"
              icon={<Database aria-hidden="true" />}
              title="Choose a table"
              description={
                tables.data
                  ? `${tables.data.length} tables. Pick one to read its rows.`
                  : "Pick a table to read its rows."
              }
            />
          )}
        </div>
      </div>
    </Page>
  );
}

function TableList({
  tables,
  error,
  current,
}: {
  tables: string[] | undefined;
  error: string | null;
  current: string | undefined;
}) {
  const [filter, setFilter] = useState("");
  const shown = tables?.filter((name) => name.includes(filter.trim().toLowerCase())) ?? [];

  return (
    <nav aria-label="Tables" className="flex flex-col gap-3">
      <Field label="Find a table">
        <Input
          type="search"
          value={filter}
          placeholder="sales, invoice…"
          onChange={(event) => setFilter(event.target.value)}
        />
      </Field>
      {error ? (
        <Notice tone="trouble" title="Tables didn’t load">
          {error}
        </Notice>
      ) : !tables ? (
        <div role="status" className="flex flex-col gap-2">
          <span className="sr-only">Loading the tables</span>
          {Array.from({ length: 8 }, (_, index) => (
            <Skeleton key={index} className="h-6" />
          ))}
        </div>
      ) : shown.length === 0 ? (
        <p className="text-ui text-ink-3">No table matches “{filter.trim()}”.</p>
      ) : (
        <ul className="flex max-h-72 flex-col overflow-y-auto lg:max-h-[calc(100vh-18rem)]">
          {shown.map((name) => (
            <li key={name}>
              <Link
                to="/admin/data"
                search={{ table: name }}
                aria-current={name === current ? "true" : undefined}
                className={cx(
                  "block truncate rounded-md px-2.5 py-1.5 font-mono text-caption text-ink-2 hover:bg-sunk hover:text-ink pointer-coarse:py-2.5",
                  name === current &&
                    "bg-selected font-medium text-brand hover:bg-selected hover:text-brand",
                )}
              >
                {name}
              </Link>
            </li>
          ))}
        </ul>
      )}
    </nav>
  );
}

function TableView({
  table,
  search,
  onChange,
}: {
  table: string;
  search: DataSearch;
  onChange: (changes: Partial<DataSearch>) => void;
}) {
  const where = search.where ?? {};
  const size = search.size ?? 50;
  const page = search.page ?? 0;
  const query: TableQuery = { table, columns: search.cols ?? [], where, page, size };
  const rows = useTableRows(query);
  const fresh = rows.data && !rows.isPlaceholderData ? rows.data : undefined;
  const filtered = Object.keys(where).length > 0;
  const columns = useTableColumns(
    table,
    query.columns.length > 0 || (fresh !== undefined && fresh.columns.length === 0 && filtered),
  );
  const allColumns =
    columns.data ?? (query.columns.length === 0 ? fresh?.columns : undefined) ?? [];
  const shownColumns = query.columns.length ? query.columns : (fresh?.columns ?? allColumns);
  const first = page * size + 1;

  return (
    <section aria-labelledby="table-title" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="table-title" className="font-mono text-title font-semibold text-ink">
          {table}
        </h2>
        {allColumns.length > 0 && (
          <ColumnPicker
            all={allColumns}
            shown={query.columns}
            onChange={(cols) => onChange({ cols, page: undefined })}
          />
        )}
      </div>

      <Filters
        columns={allColumns}
        where={where}
        onChange={(next) => onChange({ where: next, page: undefined })}
      />

      {rows.isPending ? (
        <div role="status" className="flex flex-col gap-2">
          <span className="sr-only">Reading {table}</span>
          {Array.from({ length: 6 }, (_, index) => (
            <Skeleton key={index} className="h-8" />
          ))}
        </div>
      ) : rows.isError ? (
        <Notice
          tone="trouble"
          title={
            rows.error.status === 400 ? "The table can’t be read this way" : "The table didn’t load"
          }
          requestId={rows.error.status === 400 ? null : rows.error.requestId}
          action={
            rows.error.status === 400 ? undefined : (
              <Button size="sm" onClick={() => void rows.refetch()}>
                Try again
              </Button>
            )
          }
        >
          {rows.error.message}
        </Notice>
      ) : rows.data.rows.length === 0 ? (
        <EmptyState
          className="rounded-lg border border-dashed border-rule-strong"
          icon={<Database aria-hidden="true" />}
          title={
            filtered
              ? "No rows match these filters"
              : page > 0
                ? "No more rows"
                : "This table has no rows"
          }
          action={
            filtered ? (
              <Button onClick={() => onChange({ where: undefined, page: undefined })}>
                Clear filters
              </Button>
            ) : page > 0 ? (
              <Button onClick={() => onChange({ page: undefined })}>Back to the first page</Button>
            ) : undefined
          }
        />
      ) : (
        <>
          <div className={cx(rows.isPlaceholderData && "opacity-60 transition-opacity")}>
            <Table
              density="compact"
              caption={`${table}, rows ${first} to ${first + rows.data.rows.length - 1}`}
            >
              <THead>
                <Tr>
                  {shownColumns.map((column) => (
                    <Th
                      key={column}
                      numeric={rows.data.rows.some((row) => typeof row[column] === "number")}
                    >
                      <span className="font-mono">{column}</span>
                    </Th>
                  ))}
                </Tr>
              </THead>
              <TBody>
                {rows.data.rows.map((row, index) => (
                  <Tr key={index}>
                    {shownColumns.map((column) => (
                      <CellView key={column} value={row[column] ?? null} />
                    ))}
                  </Tr>
                ))}
              </TBody>
            </Table>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-label text-ink-3 tabular-nums" aria-live="polite">
              Rows {first.toLocaleString()} to{" "}
              {(first + rows.data.rows.length - 1).toLocaleString()}
              {rows.isFetching && <Spinner className="ml-2 inline size-3.5" />}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <Field label="Rows per page" className="flex-row items-center gap-2">
                <Select
                  value={String(size)}
                  onChange={(event) =>
                    onChange({ size: Number(event.target.value) as PageSize, page: undefined })
                  }
                  className="w-20"
                >
                  {PAGE_SIZES.map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </Select>
              </Field>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  disabled={page === 0}
                  icon={<ChevronLeft aria-hidden="true" className="size-4" />}
                  onClick={() => onChange({ page: page > 1 ? page - 1 : undefined })}
                >
                  Previous
                </Button>
                <Button
                  size="sm"
                  disabled={rows.data.rows.length < size}
                  onClick={() => onChange({ page: page + 1 })}
                >
                  Next
                  <ChevronRight aria-hidden="true" className="size-4" />
                </Button>
              </div>
            </div>
          </div>
        </>
      )}
    </section>
  );
}

function CellView({ value }: { value: Cell }) {
  if (value === null) {
    return (
      <Td className="text-ink-3">
        <span aria-hidden="true">—</span>
        <span className="sr-only">empty</span>
      </Td>
    );
  }
  // As stored: ids and amounts without separators or rounding.
  if (typeof value === "number") return <Td numeric>{String(value)}</Td>;
  const text = String(value);
  return (
    <Td className="max-w-xs">
      <span className="block truncate" title={text.length > 40 ? text : undefined}>
        {text}
      </span>
    </Td>
  );
}

function ColumnPicker({
  all,
  shown,
  onChange,
}: {
  all: string[];
  /** Empty means all. */
  shown: string[];
  onChange: (columns: string[] | undefined) => void;
}) {
  const visible = new Set(shown.length ? shown : all);

  function toggle(column: string) {
    const next = new Set(visible);
    if (next.has(column)) next.delete(column);
    else next.add(column);
    const ordered = all.filter((name) => next.has(name));
    onChange(ordered.length === all.length ? undefined : ordered);
  }

  return (
    <details className="group relative">
      <summary className="inline-flex h-8 cursor-pointer list-none items-center gap-2 rounded-md border border-rule bg-surface px-3 text-label font-medium text-ink select-none hover:border-rule-strong hover:bg-sunk [&::-webkit-details-marker]:hidden">
        <Columns3 aria-hidden="true" className="size-4" />
        Columns{" "}
        <span className="text-ink-3">
          {visible.size === all.length ? "all" : `${visible.size} of ${all.length}`}
        </span>
      </summary>
      <fieldset className="absolute right-0 z-20 mt-1 flex max-h-80 w-64 flex-col gap-1 overflow-y-auto rounded-md border border-rule bg-surface p-2 shadow-float">
        <legend className="sr-only">Columns to show</legend>
        {all.map((column) => (
          <label
            key={column}
            className="flex cursor-pointer items-center gap-2 rounded-sm px-2 py-1 text-caption hover:bg-sunk"
          >
            <input
              type="checkbox"
              checked={visible.has(column)}
              // At least one column stays.
              disabled={visible.has(column) && visible.size === 1}
              onChange={() => toggle(column)}
              className="size-4 accent-brand"
            />
            <span className="font-mono">{column}</span>
          </label>
        ))}
        {visible.size < all.length && (
          <Button size="sm" variant="ghost" className="mt-1" onClick={() => onChange(undefined)}>
            Show all columns
          </Button>
        )}
      </fieldset>
    </details>
  );
}

function Filters({
  columns,
  where,
  onChange,
}: {
  columns: string[];
  where: Record<string, string>;
  onChange: (where: Record<string, string> | undefined) => void;
}) {
  const id = useId();
  const [column, setColumn] = useState("");
  const [value, setValue] = useState("");
  const chosen = column || columns[0] || "";
  const active = Object.entries(where);

  function add(event: FormEvent) {
    event.preventDefault();
    if (!chosen || !value.trim()) return;
    onChange({ ...where, [chosen]: value.trim() });
    setValue("");
  }

  function remove(name: string) {
    const rest = Object.fromEntries(Object.entries(where).filter(([key]) => key !== name));
    onChange(Object.keys(rest).length ? rest : undefined);
  }

  return (
    <div className="flex flex-col gap-3">
      {columns.length > 0 && (
        <form
          onSubmit={add}
          className="flex flex-wrap items-end gap-2"
          aria-labelledby={`${id}-title`}
        >
          <span id={`${id}-title`} className="sr-only">
            Add a filter
          </span>
          <Field label="Where" className="w-48">
            <Select value={chosen} onChange={(event) => setColumn(event.target.value)}>
              {columns.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Equals" className="w-56">
            <Input
              value={value}
              onChange={(event) => setValue(event.target.value)}
              placeholder="Exact value"
            />
          </Field>
          <Button
            type="submit"
            size="md"
            disabled={!value.trim()}
            icon={<Plus aria-hidden="true" className="size-4" />}
          >
            Add filter
          </Button>
        </form>
      )}
      {active.length > 0 && (
        <ul aria-label="Filters" className="flex flex-wrap gap-2">
          {active.map(([name, filterValue]) => (
            <li
              key={name}
              className="inline-flex h-8 items-center gap-1 rounded-full border border-rule bg-surface pr-1 pl-3 text-label"
            >
              <span className="font-mono text-ink-2">{name}</span>
              <span className="text-ink-3">=</span>
              <span className="font-medium text-ink">{filterValue}</span>
              <button
                type="button"
                aria-label={`Remove the filter on ${name}`}
                onClick={() => remove(name)}
                className="ml-0.5 inline-flex size-6 items-center justify-center rounded-full text-ink-3 hover:bg-sunk hover:text-ink pointer-coarse:size-9"
              >
                <X aria-hidden="true" className="size-3.5" />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
