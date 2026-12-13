import type { ComponentPropsWithRef, ReactNode } from "react";

import { cx } from "@/lib/cx";

import { Spinner } from "./Spinner";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type ButtonSize = "sm" | "md";

const base =
  "inline-flex shrink-0 items-center justify-center gap-2 rounded-md font-medium whitespace-nowrap " +
  "select-none transition-colors duration-150 disabled:cursor-not-allowed disabled:opacity-55 " +
  "pointer-coarse:min-h-11";

const variants: Record<ButtonVariant, string> = {
  primary: "bg-brand text-on-brand enabled:hover:bg-brand-hover",
  secondary:
    "border border-rule bg-surface text-ink enabled:hover:border-rule-strong enabled:hover:bg-sunk",
  ghost: "text-ink-2 enabled:hover:bg-sunk enabled:hover:text-ink",
  danger:
    "border border-rule bg-surface text-trouble enabled:hover:border-trouble enabled:hover:bg-trouble-soft",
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

export interface ButtonProps extends ComponentPropsWithRef<"button"> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  /** Shows a spinner, disables the button and marks it busy. */
  loading?: boolean;
  icon?: ReactNode;
  trailingIcon?: ReactNode;
}

export function Button({
  variant = "secondary",
  size = "md",
  loading = false,
  icon,
  trailingIcon,
  disabled,
  className,
  children,
  type = "button",
  ...props
}: ButtonProps) {
  return (
    <button
      type={type}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cx(base, variants[variant], sizes[size], className)}
      {...props}
    >
      {loading ? <Spinner /> : icon}
      {children}
      {trailingIcon}
    </button>
  );
}

export interface IconButtonProps extends Omit<ComponentPropsWithRef<"button">, "children"> {
  /** Accessible name; also shown as the native tooltip. */
  label: string;
  icon: ReactNode;
  variant?: ButtonVariant;
  size?: IconButtonSize;
}

export function IconButton({
  label,
  icon,
  variant = "ghost",
  size = "md",
  className,
  type = "button",
  ...props
}: IconButtonProps) {
  return (
    <button
      type={type}
      aria-label={label}
      title={label}
      className={cx(base, variants[variant], iconSizes[size], className)}
      {...props}
    >
      {icon}
    </button>
  );
}
