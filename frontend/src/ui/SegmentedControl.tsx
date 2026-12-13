import { ToggleGroup } from "radix-ui";
import type { ReactNode } from "react";

import { cx } from "@/lib/cx";

export interface SegmentOption<T extends string> {
  value: T;
  label: string;
  icon?: ReactNode;
  /** Show only the icon; the label stays as the accessible name. */
  iconOnly?: boolean;
}

interface SegmentedControlProps<T extends string> {
  /** Accessible name of the whole group. */
  label: string;
  value: T;
  onChange: (value: T) => void;
  options: ReadonlyArray<SegmentOption<T>>;
  className?: string;
}

/** One choice out of a few, always with one selected. Arrow keys move
 * between options. */
export function SegmentedControl<T extends string>({
  label,
  value,
  onChange,
  options,
  className,
}: SegmentedControlProps<T>) {
  return (
    <ToggleGroup.Root
      type="single"
      aria-label={label}
      value={value}
      // Radix sends "" when the selected item is clicked again: keep it.
      onValueChange={(next) => next && onChange(next as T)}
      className={cx("inline-flex rounded-md border border-rule bg-sunk p-0.5", className)}
    >
      {options.map((option) => (
        <ToggleGroup.Item
          key={option.value}
          value={option.value}
          aria-label={option.iconOnly ? option.label : undefined}
          title={option.iconOnly ? option.label : undefined}
          className={cx(
            "inline-flex h-7 items-center gap-1.5 rounded-sm px-2.5 text-label font-medium text-ink-2",
            "transition-colors duration-150 hover:text-ink pointer-coarse:min-h-11",
            "data-[state=on]:bg-surface data-[state=on]:text-ink data-[state=on]:shadow-[0_0_0_1px_var(--nx-rule)]",
          )}
        >
          {option.icon}
          {!option.iconOnly && option.label}
        </ToggleGroup.Item>
      ))}
    </ToggleGroup.Root>
  );
}
