import type { QueryClient } from "@tanstack/react-query";
import {
  createRootRouteWithContext,
  createRoute,
  createRouter,
  lazyRouteComponent,
  notFound,
  Outlet,
  redirect,
  type RouteComponent,
  type RouterHistory,
} from "@tanstack/react-router";

import { AssistantHome } from "@/features/assistant/AssistantHome";
import { session } from "@/features/auth/session";
import { parseSignInSearch } from "@/features/auth/sign-in-search";

import { canOpen, navItem, type NavPath } from "./navigation";
import { BootError, BootScreen, NotFoundPage, RouteError } from "./pages/errors";
import { ForbiddenError } from "./pages/forbidden";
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
  validateSearch: parseSignInSearch,
  beforeLoad: async ({ search }) => {
    await session.restore();
    if (session.getState().status === "signed-in") {
      throw redirect({ href: safeRedirect(search.redirect) });
    }
  },
  pendingComponent: BootScreen,
  // Loaded on demand: people who are signed in never need the form
  // code (react-hook-form, zod) that comes with it.
  component: lazyRouteComponent(() => import("@/features/auth/SignInPage"), "SignInPage"),
});

/** Before sign-in: ask for a reset link. Someone signed in goes home. */
const forgotPasswordRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/forgot-password",
  beforeLoad: async () => {
    await session.restore();
    if (session.getState().status === "signed-in") throw redirect({ to: "/" });
  },
  pendingComponent: BootScreen,
  component: lazyRouteComponent(
    () => import("@/features/auth/ForgotPasswordPage"),
    "ForgotPasswordPage",
  ),
});

// Emailed links. Open whether or not someone is signed in here: the
// link is for its own account, whoever uses this browser.
const resetPasswordRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/reset-password",
  component: lazyRouteComponent(
    () => import("@/features/auth/PasswordLinkPage"),
    "ResetPasswordPage",
  ),
});

const welcomeRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/welcome",
  component: lazyRouteComponent(() => import("@/features/auth/PasswordLinkPage"), "WelcomePage"),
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
function screen<TPath extends NavPath>(path: TPath, component: RouteComponent) {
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
  forgotPasswordRoute,
  resetPasswordRoute,
  welcomeRoute,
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
    screen(
      "/briefing",
      lazyRouteComponent(() => import("@/features/briefing/BriefingPage"), "BriefingPage"),
    ),
    screen(
      "/alerts",
      lazyRouteComponent(() => import("@/features/alerts/AlertsPage"), "AlertsPage"),
    ),
    // Loaded on first visit: it brings the charts with it.
    screen(
      "/insights",
      lazyRouteComponent(() => import("@/features/insights/InsightsPage"), "InsightsPage"),
    ),
    // Loaded on first visit, like the conversation screen.
    screen(
      "/documents",
      lazyRouteComponent(
        () => import("@/features/documents/DocumentSearchPage"),
        "DocumentSearchPage",
      ),
    ),
    screen(
      "/sales",
      lazyRouteComponent(() => import("@/features/sales/SalesPage"), "SalesPage"),
    ),
    screen(
      "/employees",
      lazyRouteComponent(() => import("@/features/employees/EmployeesPage"), "EmployeesPage"),
    ),
    // The admin screens load on first visit: most people never open them.
    screen(
      "/admin/usage",
      lazyRouteComponent(() => import("@/features/admin/UsagePage"), "UsagePage"),
    ),
    screen(
      "/admin/users",
      lazyRouteComponent(() => import("@/features/admin/UsersPage"), "UsersPage"),
    ),
    screen(
      "/admin/documents",
      lazyRouteComponent(() => import("@/features/admin/DocumentsPage"), "DocumentsPage"),
    ),
    screen(
      "/admin/audit",
      lazyRouteComponent(() => import("@/features/admin/AuditLogPage"), "AuditLogPage"),
    ),
    screen(
      "/admin/feedback",
      lazyRouteComponent(() => import("@/features/admin/FeedbackPage"), "FeedbackPage"),
    ),
    screen(
      "/admin/health",
      lazyRouteComponent(() => import("@/features/admin/HealthPage"), "HealthPage"),
    ),
    screen(
      "/admin/data",
      lazyRouteComponent(() => import("@/features/admin/DataBrowserPage"), "DataBrowserPage"),
    ),
    screen(
      "/account",
      lazyRouteComponent(() => import("@/features/account/AccountPage"), "AccountPage"),
    ),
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
