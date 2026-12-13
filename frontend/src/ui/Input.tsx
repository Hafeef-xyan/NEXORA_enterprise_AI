import type { ComponentPropsWithRef } from "react";

import { cx } from "@/lib/cx";

import { useFieldControl } from "./field-context";

const control =
  "w-full rounded-md border border-rule bg-surface text-ui text-ink placeholder:text-ink-3 " +
  "transition-colors duration-150 hover:border-rule-strong focus-visible:border-brand " +
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus/30 " +
  "aria-invalid:border-trouble disabled:cursor-not-allowed disabled:bg-sunk disabled:text-ink-3 " +
  "pointer-coarse:text-touch";

export function Input({ className, ...props }: ComponentPropsWithRef<"input">) {
  const field = useFieldControl(props);
  return <input {...props} {...field} className={cx(control, "h-9 px-3", className)} />;
}

export function Textarea({ className, rows = 3, ...props }: ComponentPropsWithRef<"textarea">) {
  const field = useFieldControl(props);
  return (
    <textarea
      rows={rows}
      {...props}
      {...field}
      className={cx(control, "resize-y px-3 py-2", className)}
    />
  );
}
