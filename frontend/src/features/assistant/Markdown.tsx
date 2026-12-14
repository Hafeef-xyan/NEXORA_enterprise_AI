import type { Element, ElementContent, Root } from "hast";
import type { ComponentPropsWithoutRef } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

import { cx } from "@/lib/cx";
import { ScrollArea } from "@/ui";

/** "₹ 42.6 L", "1,240", "-3.5%", "$1.2M", "18 days" is not. */
const NUMERIC = /^[-+−]?\s?[₹$€£]?\s?[\d.,]+\s?(%|L|Cr|K|k|M|B|lakh|crore)?$/;

function textOf(node: ElementContent): string {
  if (node.type === "text") return node.value;
  if (node.type === "element") return node.children.map(textOf).join("");
  return "";
}

function elements(nodes: ElementContent[], tagName: string): Element[] {
  return nodes.filter(
    (node): node is Element => node.type === "element" && node.tagName === tagName,
  );
}

/**
 * Marks table columns whose body cells are all numbers ("num" class),
 * so figures align right in tabular numerals, headers included.
 */
function rehypeNumericColumns() {
  function visit(node: Root | Element) {
    for (const child of node.children) {
      if (child.type !== "element") continue;
      if (child.tagName === "table") markTable(child);
      else visit(child);
    }
  }

  function markTable(table: Element) {
    const rows = [...elements(table.children, "thead"), ...elements(table.children, "tbody")].map(
      (section) => elements(section.children, "tr"),
    );
    const [headRows = [], bodyRows = []] = rows;
    const cellsOf = (row: Element) =>
      row.children.filter(
        (cell): cell is Element =>
          cell.type === "element" && (cell.tagName === "td" || cell.tagName === "th"),
      );

    const width = Math.max(0, ...[...headRows, ...bodyRows].map((row) => cellsOf(row).length));
    for (let column = 0; column < width; column++) {
      const values = bodyRows
        .map((row) => textOf(cellsOf(row)[column] ?? { type: "text", value: "" }).trim())
        .filter(Boolean);
      if (values.length === 0 || !values.every((value) => NUMERIC.test(value))) continue;
      for (const row of [...headRows, ...bodyRows]) {
        const cell = cellsOf(row)[column];
        if (cell) cell.properties = { ...cell.properties, className: ["num"] };
      }
    }
  }

  return (tree: Root) => visit(tree);
}

const isNum = (className: string | undefined) => className?.split(" ").includes("num") ?? false;

/** Answer typography: a briefing, not a chat bubble. Headings in an
 * answer sit below the question's own heading, so they start smaller. */
const components: Components = {
  h1: ({ node: _node, ...props }) => (
    <h3 className="mt-6 mb-2 text-title font-semibold text-ink" {...props} />
  ),
  h2: ({ node: _node, ...props }) => (
    <h3 className="mt-6 mb-2 text-title font-semibold text-ink" {...props} />
  ),
  h3: ({ node: _node, ...props }) => (
    <h4 className="mt-5 mb-1.5 text-body font-semibold text-ink" {...props} />
  ),
  h4: ({ node: _node, ...props }) => (
    <h5 className="mt-4 mb-1 text-body font-semibold text-ink" {...props} />
  ),
  p: ({ node: _node, ...props }) => <p className="my-3 first:mt-0 last:mb-0" {...props} />,
  ul: ({ node: _node, ...props }) => (
    <ul className="my-3 list-disc space-y-1 pl-5 marker:text-ink-3" {...props} />
  ),
  ol: ({ node: _node, ...props }) => (
    <ol className="my-3 list-decimal space-y-1 pl-5 marker:text-ink-3" {...props} />
  ),
  strong: ({ node: _node, ...props }) => <strong className="font-semibold text-ink" {...props} />,
  a: ({ node: _node, ...props }) => (
    <a
      className="font-medium text-brand underline underline-offset-2 hover:text-brand-hover"
      target="_blank"
      rel="noreferrer noopener"
      {...props}
    />
  ),
  blockquote: ({ node: _node, ...props }) => (
    <blockquote className="my-3 border-l-2 border-rule-strong pl-4 text-ink-2" {...props} />
  ),
  hr: () => <hr className="my-6 border-rule" />,
  code: ({ node: _node, className, ...props }) => (
    <code
      className={cx("rounded-sm bg-sunk px-1 py-0.5 font-mono text-[0.9em]", className)}
      {...props}
    />
  ),
  pre: ({ node: _node, ...props }) => (
    <ScrollArea label="Code" className="my-4 rounded-md border border-rule bg-sunk">
      <pre className="p-3 text-label [&_code]:bg-transparent [&_code]:p-0" {...props} />
    </ScrollArea>
  ),
  table: ({ node: _node, ...props }) => (
    <ScrollArea label="Table" className="my-5 rounded-md border border-rule bg-surface">
      <table className="w-full border-collapse text-ui" {...props} />
    </ScrollArea>
  ),
  thead: ({ node: _node, ...props }) => <thead className="bg-sunk/60" {...props} />,
  tr: ({ node: _node, ...props }) => (
    <tr className="border-b border-rule last:border-b-0" {...props} />
  ),
  th: ({
    node: _node,
    className,
    style,
    ...props
  }: ComponentPropsWithoutRef<"th"> & { node?: unknown }) => (
    <th
      className={cx(
        "h-9 px-3 text-left align-bottom text-label font-medium whitespace-nowrap text-ink-2",
        isNum(className) && "text-right tabular-nums",
      )}
      style={isNum(className) ? undefined : style}
      {...props}
    />
  ),
  td: ({
    node: _node,
    className,
    style,
    ...props
  }: ComponentPropsWithoutRef<"td"> & { node?: unknown }) => (
    <td
      className={cx(
        "h-10 px-3 align-top text-ink",
        isNum(className) && "text-right whitespace-nowrap tabular-nums",
      )}
      style={isNum(className) ? undefined : style}
      {...props}
    />
  ),
};

/** An answer's Markdown. Raw HTML in model output is dropped, never
 * rendered, and links open in a new tab. */
export function Markdown({ children, className }: { children: string; className?: string }) {
  return (
    <div className={cx("text-body text-ink [font-variant-numeric:tabular-nums]", className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[rehypeNumericColumns]}
        components={components}
        skipHtml
      >
        {children}
      </ReactMarkdown>
    </div>
  );
}
