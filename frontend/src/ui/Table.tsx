import { createContext, useContext, type ComponentPropsWithRef, type ReactNode } from "react";

import { cx } from "@/lib/cx";

import { ScrollArea } from "./ScrollArea";

/** compact: admin tables (36px rows). comfortable: reading (44px). */
export type TableDensity = "compact" | "comfortable";

const DensityContext = createContext<TableDensity>("comfortable");

const cellPadding: Record<TableDensity, string> = {
  compact: "px-3 py-2",
  comfortable: "px-4 py-3",
};

interface TableProps {
  density?: TableDensity;
  /** Read by screen readers; visible captions belong in the page. */
  caption: string;
  className?: string;
  children: ReactNode;
}

/** Styled table parts. Sorting, column picking and virtual rows
 * (TanStack Table) build on these in the admin screens. */
export function Table({ density = "comfortable", caption, className, children }: TableProps) {
  return (
    <DensityContext value={density}>
      <ScrollArea
        label={caption}
        className={cx("rounded-lg border border-rule bg-surface", className)}
      >
        <table className="w-full border-collapse text-ui">
          <caption className="sr-only">{caption}</caption>
          {children}
        </table>
      </ScrollArea>
    </DensityContext>
  );
}

export function THead(props: ComponentPropsWithRef<"thead">) {
  return <thead {...props} />;
}

export function TBody({ className, ...props }: ComponentPropsWithRef<"tbody">) {
  return <tbody className={cx("[&>tr:last-child>td]:border-b-0", className)} {...props} />;
}

interface RowProps extends ComponentPropsWithRef<"tr"> {
  /** Highlight on hover, for rows that open a detail view. */
  interactive?: boolean;
  selected?: boolean;
}

export function Tr({ interactive, selected, className, ...props }: RowProps) {
  return (
    <tr
      aria-selected={selected || undefined}
      className={cx(
        interactive && "cursor-pointer hover:bg-sunk",
        selected && "bg-selected hover:bg-selected",
        className,
      )}
      {...props}
    />
  );
}

interface CellProps {
  /** Right-aligned tabular figures for amounts, counts and times. */
  numeric?: boolean;
}

export function Th({
  numeric,
  className,
  scope = "col",
  ...props
}: ComponentPropsWithRef<"th"> & CellProps) {
  const density = useContext(DensityContext);
  return (
    <th
      scope={scope}
      className={cx(
        cellPadding[density],
        "border-b border-rule text-left align-bottom text-label font-medium whitespace-nowrap text-ink-3",
        numeric && "text-right",
        className,
      )}
      {...props}
    />
  );
}

export function Td({ numeric, className, ...props }: ComponentPropsWithRef<"td"> & CellProps) {
  const density = useContext(DensityContext);
  return (
    <td
      className={cx(
        cellPadding[density],
        "border-b border-rule align-top",
        numeric && "text-right whitespace-nowrap tabular-nums",
        className,
      )}
      {...props}
    />
  );
}
