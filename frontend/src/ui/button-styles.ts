import { cx } from "@/lib/cx";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type ButtonSize = "sm" | "md";

const base =
  "inline-flex shrink-0 items-center justify-center gap-2 rounded-md font-medium whitespace-nowrap " +
  "select-none transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-55 " +
  "pointer-coarse:min-h-11";

const variants: Record<ButtonVariant, string> = {
  primary: "bg-brand text-on-brand not-disabled:hover:bg-brand-hover",
  secondary:
    "border border-rule bg-surface text-ink not-disabled:hover:border-rule-strong not-disabled:hover:bg-sunk",
  ghost: "text-ink-2 not-disabled:hover:bg-sunk not-disabled:hover:text-ink",
  danger:
    "border border-rule bg-surface text-trouble not-disabled:hover:border-trouble not-disabled:hover:bg-trouble-soft",
};

const sizes: Record<ButtonSize, string> = {
  sm: "h-8 px-3 text-label",
  md: "h-9 px-3.5 text-ui",
};

export type IconButtonSize = "xs" | ButtonSize;

const iconSizes: Record<IconButtonSize, string> = {
  xs: "size-6 pointer-coarse:min-w-11",
  sm: "size-8 pointer-coarse:min-w-11",
  md: "size-9 pointer-coarse:min-w-11",
};

/** Button classes, for elements that act as buttons but are not
 * <button>: a router Link that looks like one. */
export function buttonClass({
  variant = "secondary",
  size = "md",
  className,
}: { variant?: ButtonVariant; size?: ButtonSize; className?: string } = {}): string {
  return cx(base, variants[variant], sizes[size], className);
}

export function iconButtonClass({
  variant = "ghost",
  size = "md",
  className,
}: { variant?: ButtonVariant; size?: IconButtonSize; className?: string } = {}): string {
  return cx(base, variants[variant], iconSizes[size], className);
}
