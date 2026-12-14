import { Check } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import type { ComponentPropsWithRef, ReactNode } from "react";

import { cx } from "@/lib/cx";

/** Not modal: the page behind is neither hidden from screen readers
 * nor locked. That is the WAI-ARIA menu button pattern (Tab leaves and
 * closes the menu), and it keeps focusable content out of aria-hidden
 * (axe: aria-hidden-focus). */
export function Menu(props: ComponentPropsWithRef<typeof DropdownMenu.Root>) {
  return <DropdownMenu.Root modal={false} {...props} />;
}
export const MenuTrigger = DropdownMenu.Trigger;
export const MenuRadioGroup = DropdownMenu.RadioGroup;

const item =
  "flex h-8 cursor-default items-center gap-2.5 rounded-sm px-2.5 text-ui text-ink outline-none " +
  "select-none data-[disabled]:opacity-55 data-[highlighted]:bg-sunk pointer-coarse:min-h-11 " +
  "[&_svg]:size-4 [&_svg]:shrink-0 [&_svg]:text-ink-3";

/** A menu of actions that opens from a button: arrow keys move,
 * Enter picks, Escape closes and returns focus to the button. */
export function MenuContent({
  className,
  sideOffset = 6,
  ...props
}: ComponentPropsWithRef<typeof DropdownMenu.Content>) {
  return (
    <DropdownMenu.Portal>
      <DropdownMenu.Content
        sideOffset={sideOffset}
        className={cx(
          "z-50 min-w-52 rounded-md border border-rule bg-surface p-1 text-ink shadow-float",
          "data-[state=open]:animate-fade-in data-[state=closed]:animate-fade-out",
          className,
        )}
        {...props}
      />
    </DropdownMenu.Portal>
  );
}

export function MenuItem({
  className,
  icon,
  children,
  tone = "default",
  ...props
}: ComponentPropsWithRef<typeof DropdownMenu.Item> & {
  icon?: ReactNode;
  tone?: "default" | "trouble";
}) {
  return (
    <DropdownMenu.Item
      className={cx(item, tone === "trouble" && "text-trouble [&_svg]:text-trouble", className)}
      {...props}
    >
      {icon}
      {children}
    </DropdownMenu.Item>
  );
}

export function MenuRadioItem({
  className,
  icon,
  children,
  ...props
}: ComponentPropsWithRef<typeof DropdownMenu.RadioItem> & { icon?: ReactNode }) {
  return (
    <DropdownMenu.RadioItem className={cx(item, className)} {...props}>
      {icon}
      <span className="flex-1">{children}</span>
      <DropdownMenu.ItemIndicator>
        <Check aria-hidden="true" className="text-brand!" />
      </DropdownMenu.ItemIndicator>
    </DropdownMenu.RadioItem>
  );
}

export function MenuLabel({
  className,
  ...props
}: ComponentPropsWithRef<typeof DropdownMenu.Label>) {
  return (
    <DropdownMenu.Label
      className={cx("px-2.5 pt-2 pb-1 text-caption font-medium text-ink-3", className)}
      {...props}
    />
  );
}

export function MenuSeparator() {
  return <DropdownMenu.Separator className="-mx-1 my-1 h-px bg-rule" />;
}
