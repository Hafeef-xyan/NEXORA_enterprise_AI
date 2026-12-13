import { createMemoryHistory } from "@tanstack/react-router";
import { render } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { App } from "@/app/App";
import { createAppRouter } from "@/app/router";

/** The whole app (providers, router, guards) at `path`, with its own
 * in-memory history. Pair with fakeBackend() for the API. */
export function renderApp(path = "/") {
  const router = createAppRouter({ history: createMemoryHistory({ initialEntries: [path] }) });
  const user = userEvent.setup();
  const view = render(<App router={router} />);
  return { ...view, router, user };
}
