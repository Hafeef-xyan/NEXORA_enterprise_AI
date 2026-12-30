import type { ReactNode } from "react";

import { Field, Input } from "@/ui";

/** A search box with its results as buttons below: works the same with a
 * keyboard, a screen reader and a thumb. */
export function Finder<T extends { id: number }>({
  label,
  placeholder,
  query,
  onQueryChange,
  results,
  empty,
  error,
  disabled,
  describe,
  onPick,
}: {
  label: string;
  placeholder: string;
  query: string;
  onQueryChange: (query: string) => void;
  /** The matches for `query`, from two characters on. */
  results: { data?: T[]; isError: boolean; isFetching: boolean };
  empty: string;
  error?: string | null;
  disabled?: (item: T) => boolean;
  describe: (item: T) => { title: string; detail: ReactNode };
  onPick: (item: T) => void;
}) {
  const q = query.trim();
  const shown = q.length >= 2 ? results.data : undefined;

  return (
    <div>
      <Field label={label} error={error}>
        <Input
          type="search"
          autoComplete="off"
          placeholder={placeholder}
          value={query}
          onChange={(event) => onQueryChange(event.target.value)}
          // Enter searches; it must not submit the sale.
          onKeyDown={(event) => {
            if (event.key === "Enter") event.preventDefault();
          }}
        />
      </Field>
      <p role="status" className="mt-1 text-label text-ink-3">
        {q.length >= 2 &&
          (results.isError
            ? "The search didn’t work. Try again."
            : shown && !results.isFetching && shown.length === 0
              ? empty
              : "")}
      </p>
      {shown && shown.length > 0 && (
        <ul
          aria-label={`${label}: results`}
          className="max-h-64 divide-y divide-rule overflow-y-auto rounded-md border border-rule"
        >
          {shown.map((item) => {
            const { title, detail } = describe(item);
            return (
              <li key={item.id}>
                <button
                  type="button"
                  disabled={disabled?.(item)}
                  className="block w-full cursor-pointer px-3 py-2 text-left hover:bg-sunk focus-visible:bg-sunk disabled:cursor-not-allowed disabled:hover:bg-transparent"
                  onClick={() => {
                    onPick(item);
                    onQueryChange("");
                  }}
                >
                  <span className="block truncate text-ui text-ink">{title}</span>
                  <span className="block truncate text-label text-ink-3">{detail}</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
