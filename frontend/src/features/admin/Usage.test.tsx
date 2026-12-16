import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";

import { axeViolations } from "@/test/axe";
import { auditEvent, fakeAdmin, feedbackEntry } from "@/test/fake-admin";
import { apiError, fakeBackend } from "@/test/fake-backend";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";
import { server } from "@/test/server";

import { addDays, dayKey, formatWeekday } from "./days";

// The screen counts back from the real clock, so the events do too.
const today = new Date();
const daysAgo = (days: number, hour = 9) =>
  new Date(today.getFullYear(), today.getMonth(), today.getDate() - days, hour).toISOString();
const weekStart = addDays(today, -6);

function turn(id: number, at: string, detail: Record<string, unknown>, overrides = {}) {
  return auditEvent(id, "chat", {
    created_at: at,
    resource: `conv-${id}`,
    detail: { access_denied: [], error: null, request_id: `req-${id}`, ...detail },
    ...overrides,
  });
}

const EVENTS = [
  turn(1, daysAgo(10), {
    agents: ["inventory"],
    agent_status: { inventory: "completed" },
    duration_ms: 5_000,
  }),
  turn(2, daysAgo(2), {
    agents: ["sales"],
    agent_status: { sales: "completed" },
    duration_ms: 40_000,
  }),
  turn(
    3,
    daysAgo(2, 10),
    { agents: ["knowledge"], agent_status: { knowledge: "completed" }, duration_ms: 60_000 },
    { role: "hr", username: "fathima.joseph.3" },
  ),
  turn(
    4,
    daysAgo(1),
    { agents: [], agent_status: {}, access_denied: ["finance"], duration_ms: null },
    { status: "denied" },
  ),
  turn(
    5,
    daysAgo(0, 0),
    {
      agents: ["sales", "finance"],
      agent_status: { sales: "completed", finance: "completed" },
      duration_ms: 130_000,
    },
    { role: "admin", username: "nikhil.nair.7" },
  ),
  auditEvent(6, "access_denied", { created_at: daysAgo(1), resource: "finance" }),
];

const RATINGS = [
  feedbackEntry(1, { rating: "down", updated_at: daysAgo(1) }),
  feedbackEntry(2, { rating: "up", updated_at: daysAgo(2) }),
];

function signedInAdmin(options: Parameters<typeof fakeAdmin>[0] = {}) {
  fakeBackend({ signedInAs: userWithRole("admin") });
  return fakeAdmin({ events: EVENTS, feedback: RATINGS, ...options });
}

const tile = (label: string) => screen.getByText(label, { selector: "dt" }).parentElement!;
const card = (title: string) => screen.getByRole("region", { name: title });

describe("usage", () => {
  it("counts the last 7 days from the audit log and ratings, and says which days", async () => {
    const calls = signedInAdmin();
    const { container } = renderApp("/admin/usage");

    expect(await screen.findByText("Chat turns", { selector: "dt" })).toBeInTheDocument();
    expect(within(tile("Chat turns")).getByText("4")).toBeInTheDocument();
    expect(within(tile("Chat turns")).getByText("0.6 a day on average")).toBeInTheDocument();
    expect(within(tile("Failed or refused")).getByText("1")).toBeInTheDocument();
    expect(
      within(tile("Failed or refused")).getByText("25% of turns · 0 failed, 1 refused"),
    ).toBeInTheDocument();
    expect(within(tile("Median answer time")).getByText("1 min 00 s")).toBeInTheDocument();
    expect(within(tile("Rated helpful")).getByText("50%")).toBeInTheDocument();
    expect(within(tile("Rated helpful")).getByText("1 of 2 ratings")).toBeInTheDocument();
    expect(
      screen.getByRole("meter", { name: "Share of ratings that were helpful" }),
    ).toHaveAttribute("aria-valuenow", "50");

    // The range is stated, from its first whole day to today.
    expect(screen.getByText(/ to .* · counted at /)).toHaveTextContent(
      weekStart.toLocaleDateString(undefined, { month: "short", day: "numeric" }),
    );

    // Each kind of event was read from the range's first local midnight.
    const since = weekStart.toISOString();
    expect(calls.audit.map((url) => url.searchParams.get("action")).sort()).toEqual([
      "access_denied",
      "chat",
      "prompt_injection_suspected",
    ]);
    for (const url of [...calls.audit, ...calls.feedback]) {
      expect(url.searchParams.get("since")).toBe(since);
      expect(url.searchParams.get("limit")).toBe("500");
    }

    expect(await axeViolations(container)).toEqual([]);
  });

  it("keeps the range in the address and recounts for it", async () => {
    signedInAdmin();
    const { user, router } = renderApp("/admin/usage");
    await screen.findByText("Chat turns", { selector: "dt" });

    await user.click(screen.getByRole("radio", { name: "Last 30 days" }));
    expect(router.state.location.search).toEqual({ range: "30d" });
    await waitFor(() => expect(within(tile("Chat turns")).getByText("5")).toBeInTheDocument());
    expect(card("Turns per day")).toBeInTheDocument();

    await user.click(screen.getByRole("radio", { name: "Last 90 days" }));
    expect(await screen.findByRole("region", { name: "Turns per week" })).toBeInTheDocument();

    // The default range keeps the address clean.
    await user.click(screen.getByRole("radio", { name: "Last 7 days" }));
    expect(router.state.location.search).toEqual({});
  });

  it("drops a range it doesn't know", async () => {
    signedInAdmin();
    renderApp("/admin/usage?range=forever");
    expect(await screen.findByRole("radio", { name: "Last 7 days" })).toBeChecked();
  });

  it("shows each chart as a table too", async () => {
    signedInAdmin();
    const { user } = renderApp("/admin/usage");
    await screen.findByText("Chat turns", { selector: "dt" });

    await user.click(screen.getByRole("button", { name: "Show table: Turns per day" }));
    const table = within(card("Turns per day")).getByRole("table", { name: "Chat turns per day" });
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(8);
    expect(
      within(rows.at(-1)!)
        .getAllByRole("cell")
        .map((cell) => cell.textContent),
    ).toEqual([formatWeekday(today), "1", "1", "0", "1", "1", "0", "0", "0", "0"]);
    expect(within(card("Turns per day")).queryByRole("group")).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Show chart: Turns per day" }));
    expect(within(card("Turns per day")).getByRole("group")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Show table: Agents" }));
    const agents = within(card("Agents")).getByRole("table", {
      name: "Turns each agent answered in",
    });
    expect(within(agents).getByRole("row", { name: "Sales 2 50% 0" })).toBeInTheDocument();
  });

  it("reads each day out from the keyboard, and shows it on hover", async () => {
    // jsdom lays nothing out: give the chart a width so it draws.
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(700);
    signedInAdmin();
    const { user, container } = renderApp("/admin/usage");
    await screen.findByText("Chat turns", { selector: "dt" });

    const chart = within(card("Turns per day")).getByRole("group");
    const spoken = container.querySelector<HTMLElement>('[aria-live="polite"]')!;
    chart.focus();
    await waitFor(() =>
      expect(spoken).toHaveTextContent(
        `${formatWeekday(today)}: 1 turn, 1 answered, 0 failed or refused. Sales 1 · Finance 1.`,
      ),
    );
    await user.keyboard("{ArrowLeft}");
    expect(spoken).toHaveTextContent(
      `${formatWeekday(addDays(today, -1))}: 1 turn, 0 answered, 1 failed or refused. No agent ran.`,
    );
    await user.keyboard("{Home}");
    expect(spoken).toHaveTextContent(`${formatWeekday(weekStart)}: 0 turns`);
    await user.keyboard("{Escape}");
    expect(spoken).toBeEmptyDOMElement();

    // Pointing at the right edge picks today's column.
    const overlay = chart.querySelector('rect[fill="transparent"]')!;
    await user.pointer({ target: overlay, coords: { clientX: 650, clientY: 100 } });
    expect(await within(card("Turns per day")).findByText("Sales 1 · Finance 1")).toBeVisible();

    // Bars show their details on hover too.
    await user.hover(within(card("Agents")).getByRole("listitem", { name: /^Documents:/ }));
    expect(within(card("Agents")).getByText("of all turns")).toBeInTheDocument();
  });

  it("links each count that needs a look to the same events in the audit log", async () => {
    signedInAdmin();
    const { user, router } = renderApp("/admin/usage");
    const look = await screen.findByRole("region", { name: "Needs a look" });

    // Nothing to open for a count of zero.
    expect(within(look).queryByRole("link", { name: "Open failed turns" })).not.toBeInTheDocument();
    expect(within(look).getByRole("link", { name: "Open not-helpful ratings" })).toHaveAttribute(
      "href",
      "/admin/feedback",
    );
    expect(within(look).getByRole("link", { name: "Open the slowest answer" })).toHaveAttribute(
      "href",
      "/admin/audit?resource=conv-5&event=5",
    );

    await user.click(within(look).getByRole("link", { name: "Open refused turns" }));
    expect(router.state.location.search).toEqual({
      action: "chat",
      status: "denied",
      since: dayKey(weekStart),
    });
    const table = await screen.findByRole("table", { name: "Audit events, newest first" });
    expect(within(table).getAllByRole("row")).toHaveLength(2);
    expect(screen.getByRole("combobox", { name: "Time" })).toHaveDisplayValue(
      `Since ${formatWeekday(weekStart)}`,
    );
  });

  it("says when nothing was asked in the range", async () => {
    signedInAdmin({ events: [], feedback: [] });
    renderApp("/admin/usage");
    expect(await screen.findByText("No chat turns in this range")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Turns per day" })).not.toBeInTheDocument();
  });

  it("says when a range was cut short at the read limit", async () => {
    signedInAdmin();
    let pages = 0;
    server.use(
      http.get("*/api/v1/admin/audit", ({ request }) => {
        const url = new URL(request.url);
        if (url.searchParams.get("action") !== "chat") return HttpResponse.json([]);
        pages += 1;
        const offset = Number(url.searchParams.get("offset"));
        return HttpResponse.json(
          Array.from({ length: 500 }, (_, index) =>
            turn(offset + index + 1, daysAgo(0, 0), { agents: [], agent_status: {} }),
          ),
        );
      }),
    );
    renderApp("/admin/usage");

    expect(await screen.findByText("Part of this range wasn’t counted")).toBeInTheDocument();
    expect(screen.getByText(/Only the latest 2,000 chat turns were read/)).toBeInTheDocument();
    expect(within(tile("Chat turns")).getByText("2,000")).toBeInTheDocument();
    expect(pages).toBe(4);
  });

  it("says when the figures didn't load, and tries again", async () => {
    signedInAdmin();
    server.use(
      // A 4xx: the client doesn't retry it, so the notice shows at once.
      http.get("*/api/v1/admin/audit", () =>
        apiError(403, "forbidden", "You don’t have permission to do this."),
      ),
    );
    const { user } = renderApp("/admin/usage");

    const notice = await screen.findByRole("alert");
    expect(notice).toHaveTextContent("Usage didn’t load");
    expect(notice).toHaveTextContent("You don’t have permission to do this.");
    expect(notice).toHaveTextContent("req-403");

    server.resetHandlers();
    signedInAdmin();
    await user.click(within(notice).getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("Chat turns", { selector: "dt" })).toBeInTheDocument();
  });

  it("is for admins only", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    renderApp("/admin/usage");
    expect(await screen.findByText("Usage isn’t available for your role")).toBeInTheDocument();
  });
});
