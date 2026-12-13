import { QueryClientProvider } from "@tanstack/react-query";
import { RouterProvider } from "@tanstack/react-router";
import { useEffect } from "react";

import { session } from "@/features/auth/session";
import { ThemeProvider, ToastProvider } from "@/ui";

import { queryClient } from "./queryClient";
import { router as appRouter } from "./router";

/**
 * Providers, and the link between the session and the router: when the
 * session changes (sign-in, sign-out, an ended session, another tab),
 * the route guards run again and send the person where they belong.
 */
export function App({ router = appRouter }: { router?: typeof appRouter }) {
  useEffect(
    () =>
      session.subscribe(() => {
        // Never show the next person the last one's data.
        if (session.getState().status === "signed-out") queryClient.clear();
        void router.invalidate();
      }),
    [router],
  );

  return (
    <ThemeProvider>
      <ToastProvider>
        <QueryClientProvider client={queryClient}>
          <RouterProvider router={router} />
        </QueryClientProvider>
      </ToastProvider>
    </ThemeProvider>
  );
}
