import { X } from "lucide-react";
import { Dialog as RadixDialog } from "radix-ui";
import type { ReactNode } from "react";

import { cx } from "@/lib/cx";

import { IconButton } from "./Button";

export const Dialog = RadixDialog.Root;
export const DialogTrigger = RadixDialog.Trigger;
export const DialogClose = RadixDialog.Close;

interface OverlayContentProps {
  title: string;
  /** Read with the title by screen readers. */
  description?: ReactNode;
  /** Buttons, right-aligned; put the main action last. */
  footer?: ReactNode;
  children?: ReactNode;
  className?: string;
}

const drawerWidths = { sm: "max-w-[300px]", md: "max-w-[480px]", lg: "max-w-[640px]" };

const overlay =
  "fixed inset-0 z-50 bg-overlay data-[state=open]:animate-fade-in data-[state=closed]:animate-fade-out";

/** A modal dialog: focus is trapped inside, Escape and the close
 * button dismiss it, focus returns to the trigger. */
export function DialogContent({
  title,
  description,
  footer,
  children,
  className,
}: OverlayContentProps) {
  return (
    <RadixDialog.Portal>
      <RadixDialog.Overlay className={overlay} />
      <RadixDialog.Content
        // Radix warns without a description; opt out explicitly when absent.
        {...(description ? {} : { "aria-describedby": undefined })}
        className={cx(
          "fixed top-1/2 left-1/2 z-50 flex max-h-[85vh] w-[calc(100vw-2rem)] max-w-md",
          "-translate-x-1/2 -translate-y-1/2 flex-col rounded-lg bg-surface text-ink shadow-float",
          "focus:outline-none data-[state=open]:animate-pop-in data-[state=closed]:animate-pop-out",
          className,
        )}
      >
        <header className="flex items-start gap-3 px-5 pt-5 pb-3">
          <div className="flex min-w-0 flex-1 flex-col gap-1">
            <RadixDialog.Title className="text-title font-semibold">{title}</RadixDialog.Title>
            {description && (
              <RadixDialog.Description className="text-ui text-ink-2">
                {description}
              </RadixDialog.Description>
            )}
          </div>
          <RadixDialog.Close asChild>
            <IconButton
              size="sm"
              label="Close"
              icon={<X aria-hidden="true" className="size-4" />}
            />
          </RadixDialog.Close>
        </header>
        {children && <div className="overflow-y-auto px-5 pb-2">{children}</div>}
        {footer && <footer className="flex justify-end gap-2 px-5 pt-3 pb-5">{footer}</footer>}
      </RadixDialog.Content>
    </RadixDialog.Portal>
  );
}

/** A side panel: details next to a list (an audit row, a table
 * record) from the right, or the navigation on small screens from the
 * left. Same behaviour as a dialog. */
export function DrawerContent({
  title,
  description,
  footer,
  children,
  className,
  width = "md",
  side = "right",
  hideHeader = false,
}: OverlayContentProps & {
  width?: "sm" | "md" | "lg";
  side?: "left" | "right";
  /** Keep the title for screen readers only, when the content brings
   * its own heading (the navigation drawer). */
  hideHeader?: boolean;
}) {
  return (
    <RadixDialog.Portal>
      <RadixDialog.Overlay className={overlay} />
      <RadixDialog.Content
        {...(description ? {} : { "aria-describedby": undefined })}
        className={cx(
          "fixed inset-y-0 z-50 flex w-full flex-col bg-surface text-ink shadow-float focus:outline-none",
          drawerWidths[width],
          side === "right"
            ? "right-0 data-[state=open]:animate-slide-in-right data-[state=closed]:animate-slide-out-right"
            : "left-0 data-[state=open]:animate-slide-in-left data-[state=closed]:animate-slide-out-left",
          className,
        )}
      >
        {hideHeader ? (
          <RadixDialog.Title className="sr-only">{title}</RadixDialog.Title>
        ) : (
          <header className="flex items-start gap-3 border-b border-rule px-5 py-4">
            <div className="flex min-w-0 flex-1 flex-col gap-1">
              <RadixDialog.Title className="text-title font-semibold">{title}</RadixDialog.Title>
              {description && (
                <RadixDialog.Description className="text-ui text-ink-2">
                  {description}
                </RadixDialog.Description>
              )}
            </div>
            <RadixDialog.Close asChild>
              <IconButton
                size="sm"
                label="Close"
                icon={<X aria-hidden="true" className="size-4" />}
              />
            </RadixDialog.Close>
          </header>
        )}
        <div className={cx("flex-1 overflow-y-auto", !hideHeader && "px-5 py-4")}>{children}</div>
        {footer && (
          <footer className="flex justify-end gap-2 border-t border-rule px-5 py-4">
            {footer}
          </footer>
        )}
      </RadixDialog.Content>
    </RadixDialog.Portal>
  );
}
