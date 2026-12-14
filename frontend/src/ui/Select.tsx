import { ChevronDown } from "lucide-react";
import type { ComponentPropsWithRef } from "react";

import { cx } from "@/lib/cx";

import { useFieldControl } from "./field-context";
import { control } from "./Input";

/** A native select, styled like the inputs: the browser's own list is
 * the most accessible one on every device. Put it in a Field. */
export function Select({ className, children, ...props }: ComponentPropsWithRef<"select">) {
  const field = useFieldControl(props);
  return (
    <div className={cx("relative", className)}>
      <select {...props} {...field} className={cx(control, "h-9 appearance-none pr-8 pl-3")}>
        {children}
      </select>
      <ChevronDown
        aria-hidden="true"
        className="pointer-events-none absolute top-1/2 right-2.5 size-4 -translate-y-1/2 text-ink-3"
      />
    </div>
  );
}
