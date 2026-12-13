import { CircleAlert } from "lucide-react";
import { useId, type ReactNode } from "react";

import { cx } from "@/lib/cx";

import { FieldContext } from "./field-context";

interface FieldProps {
  label: string;
  /** Help shown under the control. */
  hint?: ReactNode;
  /** Validation message; marks the control invalid. */
  error?: string | null;
  /** Shown after the label, e.g. "Optional". */
  aside?: ReactNode;
  className?: string;
  children: ReactNode;
}

/** Label, hint and error for one control (Input, Textarea). The
 * control picks up its id and aria attributes from the field. */
export function Field({ label, hint, error, aside, className, children }: FieldProps) {
  const id = useId();
  const hintId = hint ? `${id}-hint` : undefined;
  const errorId = error ? `${id}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(" ") || undefined;

  return (
    <div className={cx("flex flex-col gap-1.5", className)}>
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={id} className="text-label font-medium text-ink">
          {label}
        </label>
        {aside && <span className="text-label text-ink-3">{aside}</span>}
      </div>
      <FieldContext value={{ id, describedBy, invalid: Boolean(error) }}>{children}</FieldContext>
      {hint && (
        <p id={hintId} className="text-label text-ink-3">
          {hint}
        </p>
      )}
      {error && (
        <p id={errorId} className="flex items-start gap-1.5 text-label text-trouble">
          <CircleAlert aria-hidden="true" className="mt-px size-3.5 shrink-0" />
          {error}
        </p>
      )}
    </div>
  );
}
