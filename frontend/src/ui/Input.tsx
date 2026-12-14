import { Eye, EyeOff } from "lucide-react";
import { useState, type ComponentPropsWithRef } from "react";

import { cx } from "@/lib/cx";

import { IconButton } from "./Button";
import { useFieldControl } from "./field-context";

/** The shared look of text inputs and selects. */
export const control =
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

/** A password input with a button that shows what was typed. */
export function PasswordInput({
  className,
  ...props
}: Omit<ComponentPropsWithRef<"input">, "type">) {
  const [visible, setVisible] = useState(false);
  return (
    <div className="relative">
      <Input {...props} type={visible ? "text" : "password"} className={cx("pr-10", className)} />
      <IconButton
        size="sm"
        label="Show password"
        aria-pressed={visible}
        icon={
          visible ? (
            <EyeOff aria-hidden="true" className="size-4" />
          ) : (
            <Eye aria-hidden="true" className="size-4" />
          )
        }
        onClick={() => setVisible((value) => !value)}
        className="absolute top-1/2 right-0.5 -translate-y-1/2 pointer-coarse:right-0"
      />
    </div>
  );
}
