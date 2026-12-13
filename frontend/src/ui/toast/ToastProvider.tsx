import { CircleAlert, CircleCheck, Info, X } from "lucide-react";
import { Toast as RadixToast } from "radix-ui";
import { useCallback, useRef, useState, type ReactNode } from "react";

import { ToastContext, type ToastInput, type ToastTone } from "./toast-context";

const icons: Record<ToastTone, ReactNode> = {
  info: <Info aria-hidden="true" className="size-4 text-ink-2" />,
  good: <CircleCheck aria-hidden="true" className="size-4 text-good" />,
  trouble: <CircleAlert aria-hidden="true" className="size-4 text-trouble" />,
};

// Time for the exit animation before the toast leaves the list.
const EXIT_MS = 200;

interface ActiveToast extends ToastInput {
  id: number;
  open: boolean;
}

/** Brief confirmations ("Password changed") in the bottom-right corner.
 * Errors that need action belong inline (Notice), not in a toast. */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ActiveToast[]>([]);
  const nextId = useRef(0);

  const show = useCallback((toast: ToastInput) => {
    const id = nextId.current++;
    setToasts((current) => [...current, { ...toast, id, open: true }]);
  }, []);

  const close = useCallback((id: number) => {
    setToasts((current) => current.map((t) => (t.id === id ? { ...t, open: false } : t)));
    setTimeout(() => setToasts((current) => current.filter((t) => t.id !== id)), EXIT_MS);
  }, []);

  return (
    <RadixToast.Provider swipeDirection="right" label="Notifications">
      <ToastContext value={show}>{children}</ToastContext>
      {toasts.map((toast) => {
        const tone = toast.tone ?? "info";
        return (
          <RadixToast.Root
            key={toast.id}
            open={toast.open}
            onOpenChange={(open) => !open && close(toast.id)}
            duration={toast.duration ?? (tone === "trouble" ? 8000 : 5000)}
            type={tone === "trouble" ? "foreground" : "background"}
            className="flex items-start gap-3 rounded-lg bg-surface px-4 py-3 text-ink shadow-float data-[state=closed]:animate-fade-out data-[state=open]:animate-slide-in-right data-[swipe=end]:animate-slide-out-right data-[swipe=move]:translate-x-(--radix-toast-swipe-move-x)"
          >
            <span className="mt-0.5 shrink-0">{icons[tone]}</span>
            <div className="flex min-w-0 flex-1 flex-col gap-0.5">
              <RadixToast.Title className="font-medium">{toast.title}</RadixToast.Title>
              {toast.description && (
                <RadixToast.Description className="text-ink-2">
                  {toast.description}
                </RadixToast.Description>
              )}
            </div>
            <RadixToast.Close
              aria-label="Dismiss"
              className="-mt-0.5 -mr-1 flex size-6 shrink-0 items-center justify-center rounded-sm text-ink-3 hover:bg-sunk hover:text-ink"
            >
              <X aria-hidden="true" className="size-4" />
            </RadixToast.Close>
          </RadixToast.Root>
        );
      })}
      <RadixToast.Viewport className="fixed right-0 bottom-0 z-[60] flex w-full max-w-sm flex-col gap-2 p-4 outline-none" />
    </RadixToast.Provider>
  );
}
