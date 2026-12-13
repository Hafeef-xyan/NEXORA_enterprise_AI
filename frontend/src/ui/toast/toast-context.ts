import { createContext } from "react";

export type ToastTone = "info" | "good" | "trouble";

export interface ToastInput {
  title: string;
  description?: string;
  tone?: ToastTone;
  /** Milliseconds before it hides; trouble toasts stay a little longer. */
  duration?: number;
}

export type ShowToast = (toast: ToastInput) => void;

export const ToastContext = createContext<ShowToast | null>(null);
