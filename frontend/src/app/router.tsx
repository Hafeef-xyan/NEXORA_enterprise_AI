import type { QueryClient } from "@tanstack/react-query";
import {
  createRootRouteWithContext,
  createRoute,
  createRouter,
  lazyRouteComponent,
  notFound,
  Outlet,
  redirect,
  type RouterHistory,
} from "@tanstack/react-router";
import type { ReactNode } from "react";

import { AccountPage } from "@/features/account/AccountPage";
import { AssistantHome } from "@/features/assistant/AssistantHome";
import { session } from "@/features/auth/session";
import { signInSearch } from "@/features/auth/sign-in-search";
import { SignInPage } from "@/features/auth/SignInPage";

import { canOpen, navItem, type NavPath } from "./navigation";
import { BootError, BootScreen, NotFoundPage, RouteError } from "./pages/errors";
import { ForbiddenError } from "./pages/forbidden";
import { UpcomingScreen } from "./pages/UpcomingScreen";
import { queryClient } from "./queryClient";
import { safeRedirect } from "./redirect";
import { AppShell } from "./shell/AppShell";

interface RouterContext {
  queryClient: QueryClient;
}

const rootRoute = createRootRouteWithContext<RouterContext>()({
  component: Outlet,
  notFoundComponent: NotFoundPage,
});

const signInRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/sign-in",
  validateSearch: signInSearch,
  beforeLoad: async ({ search }) => {
    await session.restore();
    if (session.getState().status === "signed-in") {
      throw redirect({ href: safeRedirect(search.redirect) });
    }
  },
  pendingComponent: BootScreen,
  component: SignInPage,
});

/** Every signed-in screen: the shell around them, and the gate. */
const appRoute = createRoute({
  getParentRoute: () => rootRoute,
  id: "app",
  beforeLoad: async ({ location }) => {
    await session.restore();
    const state = session.getState();
    // The API could not be reached, so it is unknown whether a session
    // exists: BootError offers to try again.
    if (state.status === "unknown") throw state.error ?? new Error("The session is unknown.");
    if (state.status === "signed-out") {
      // Come back here after signing in, unless the person chose to
      // leave (sign out, password change): then start fresh.
      const returnable = state.reason === null || state.reason === "session-ended";
      const back = returnable && location.href !== "/" ? location.href : undefined;
      throw redirect({
        to: "/sign-in",
        search: { redirect: back, reason: state.reason ?? undefined },
      });
    }
  },
  pendingComponent: BootScreen,
  errorComponent: BootError,
  notFoundComponent: NotFoundPage,
  component: AppShell,
});

/** Refuse a screen the user's permissions do not include. The nav
 * never offers it; this covers typed or shared links. */
function guard(path: NavPath) {
  return () => {
    const state = session.getState();
    const item = navItem(path);
    if (state.status === "signed-in" && !canOpen(state.user, item)) {
      throw new ForbiddenError(item);
    }
  };
}

// Generic in the path, so each route keeps its literal path: a union
// here would give every route id the type string and untype the router.
function screen<TPath extends NavPath>(path: TPath, component: () => ReactNode) {
  return createRoute({
    getParentRoute: () => appRoute,
    path,
    beforeLoad: guard(path),
    component,
  });
}

/** The component kit, in development only. Loaded on demand, so a
 * production build never downloads it. */
const kitRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/kit",
  beforeLoad: () => {
    if (!import.meta.env.DEV) throw notFound();
  },
  component: lazyRouteComponent(() => import("@/features/kit/KitPage"), "KitPage"),
});

const routeTree = rootRoute.addChildren([
  signInRoute,
  appRoute.addChildren([
    screen("/", AssistantHome),
    // Everyone signed in has conversations; the API returns only their own.
    createRoute({
      getParentRoute: () => appRoute,
      path: "/conversations/$conversationId",
      // Loaded on first visit: it brings the Markdown renderer with it.
      component: lazyRouteComponent(
        () => import("@/features/assistant/ConversationPage"),
        "ConversationRoute",
      ),
    }),
    screen("/documents", () => (
      <UpcomingScreen
        path="/documents"
        summary="Ask company documents directly, without the agents, and see whether each answer is backed by its sources."
      />
    )),
    screen("/admin/usage", () => (
      <UpcomingScreen
        path="/admin/usage"
        summary="Turns per day by agent, failure rate and response times, from the audit log."
      />
    )),
    screen("/admin/audit", () => (
      <UpcomingScreen
        path="/admin/audit"
        summary="Every sign-in, question and data read, filterable by user, action, status and time."
      />
    )),
    screen("/admin/feedback", () => (
      <UpcomingScreen
        path="/admin/feedback"
        summary="Answers people rated, not-helpful first, with their comments."
      />
    )),
    screen("/admin/health", () => (
      <UpcomingScreen
        path="/admin/health"
        summary="Status and latency of the database, vector store, models, MCP server, RAG and Redis."
      />
    )),
    screen("/admin/data", () => (
      <UpcomingScreen
        path="/admin/data"
        summary="Browse ERP tables with column and filter controls. Every read is audited."
      />
    )),
    screen("/account", AccountPage),
    // Unknown addresses: inside the shell, and only after sign-in.
    createRoute({ getParentRoute: () => appRoute, path: "$", component: NotFoundPage }),
  ]),
  kitRoute,
]);

export function createAppRouter(options: { history?: RouterHistory } = {}) {
  return createRouter({
    routeTree,
    history: options.history,
    context: { queryClient },
    defaultPreload: "intent",
    defaultPendingMs: 300,
    defaultErrorComponent: RouteError,
    scrollRestoration: true,
  });
}

export const router = createAppRouter();

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}
