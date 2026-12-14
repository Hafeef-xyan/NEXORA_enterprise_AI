import { QueryClient } from "@tanstack/react-query";

import { ApiError } from "@/lib/api/errors";

/** Server data cache. Cleared when the session ends, so the next
 * person to sign in on this tab never sees the last one's data. */
export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      // A 4xx will not change on retry; a network error or 5xx might.
      retry: (failures, error) =>
        !(error instanceof ApiError && error.status >= 400 && error.status < 500) && failures < 2,
    },
    mutations: { retry: false },
  },
});

// Every query and mutation reaches the API through unwrap() or
// toApiError(), so a failure is always an ApiError (an aborted request
// is a cancellation, not an error): screens can read its code, status
// and request id without checking.
declare module "@tanstack/react-query" {
  interface Register {
    defaultError: ApiError;
  }
}
