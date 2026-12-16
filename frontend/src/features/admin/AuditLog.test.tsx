import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";

import { axeViolations } from "@/test/axe";
import { auditEvent, fakeAdmin } from "@/test/fake-admin";
import { apiError, fakeBackend } from "@/test/fake-backend";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";
import { server } from "@/test/server";

/** A chat turn and what it caused, as the backend writes them. */
const TURN = [
  auditEvent(1, "login", { detail: { request_id: "req-login" } }),
  auditEvent(2, "knowledge_search", {
    resource: "conv-1",
    detail: {
      request_id: "req-turn",
      query: "annual leave days",
      retrieved_count: 3,
      grounding: { grounded: true, unknown_citations: [], unsupported_numbers: [] },
    },
  }),
  auditEvent(3, "chat", {
    resource: "conv-1",
    detail: {
      request_id: "req-turn",
      question: "How many days of annual leave do employees get?",
      agents: ["knowledge"],
      strategy: "single",
      agent_status: { knowledge: "completed" },
      access_denied: [],
      error: null,
      duration_ms: 57968,
    },
  }),
  auditEvent(4, "login", {
    status: "failure",
    user_id: null,
    username: "nobody.here",
    role: null,
    detail: { reason: "unknown user" },
  }),
];

const table = () => screen.findByRole("table", { name: "Audit events, newest first" });

describe("audit log", () => {
  it("lists events newest first and opens one with the rest of its request", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin({ events: TURN });
    const { user, router } = renderApp("/admin/audit");

    const rows = within(await table())
      .getAllByRole("row")
      .slice(1);
    expect(rows.map((row) => within(row).getByRole("link").textContent)).toEqual([
      "Sign-in",
      "Chat turn",
      "Document search",
      "Sign-in",
    ]);
    // Failures stand out; success is said quietly.
    const details = (row: HTMLElement) => within(row).getAllByRole("cell")[3]!;
    expect(within(rows[0]!).getByText("Failed")).toBeInTheDocument();
    expect(details(rows[0]!)).toHaveTextContent("unknown user");
    expect(details(rows[1]!)).toHaveTextContent("How many days of annual leave do employees get?");
    // On a phone the action cell carries the rest of the row.
    expect(within(rows[0]!).getAllByRole("cell")[2]).toHaveTextContent(
      /^Sign-inunknown user.* · nobody\.here$/,
    );

    await user.click(within(rows[1]!).getByRole("link", { name: "Chat turn" }));

    const panel = await screen.findByRole("dialog", { name: "Chat turn" });
    expect(router.state.location.search).toMatchObject({ event: 3 });
    expect(within(panel).getByText("Documents · done")).toBeInTheDocument();
    expect(within(panel).getByText("58.0 s")).toBeInTheDocument();
    expect(within(panel).getByText("One agent")).toBeInTheDocument();

    // The turn's other events, oldest first, from the request id.
    const story = await within(panel).findByRole("list");
    const steps = within(story).getAllByRole("listitem");
    expect(steps.map((step) => step.textContent)).toEqual([
      expect.stringMatching(/Document search.*annual leave days/),
      expect.stringMatching(/Chat turn \(this event\)/),
    ]);
    expect(await axeViolations()).toEqual([]);

    await user.click(within(story).getByRole("link", { name: "Document search" }));
    expect(await screen.findByRole("dialog", { name: "Document search" })).toHaveTextContent(
      "Checked against the sources",
    );
    expect(router.state.location.search).toMatchObject({ request: "req-turn", event: 2 });
    // The log behind it now shows that request only.
    await waitFor(() =>
      expect(
        within(screen.getByRole("table", { hidden: true })).getAllByRole("row", { hidden: true }),
      ).toHaveLength(3),
    );
  });

  it("keeps the filters in the address and sends them to the API", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    const calls = fakeAdmin({ events: TURN });
    const { user, router } = renderApp("/admin/audit?action=chat");

    const rows = within(await table())
      .getAllByRole("row")
      .slice(1);
    expect(rows).toHaveLength(1);
    expect(screen.getByRole("combobox", { name: "Action" })).toHaveValue("chat");
    expect(calls.audit.at(-1)!.searchParams.get("action")).toBe("chat");

    await user.selectOptions(screen.getByRole("combobox", { name: "Status" }), "failure");

    expect(await screen.findByText("No events match these filters")).toBeInTheDocument();
    expect(router.state.location.search).toEqual({ action: "chat", status: "failure" });
    expect(calls.audit.at(-1)!.searchParams.get("status")).toBe("failure");

    await user.selectOptions(screen.getByRole("combobox", { name: "Time" }), "24h");
    await waitFor(() => expect(calls.audit.at(-1)!.searchParams.get("since")).not.toBeNull());

    await user.click(screen.getAllByRole("button", { name: "Clear filters" })[0]!);
    expect(within(await table()).getAllByRole("row")).toHaveLength(5);
    expect(router.state.location.search).toEqual({});
  });

  it("narrows to one user from an event", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    const calls = fakeAdmin({ events: TURN });
    const { user, router } = renderApp("/admin/audit?event=3");

    const panel = await screen.findByRole("dialog", { name: "Chat turn" });
    await user.click(within(panel).getByRole("link", { name: "All events by vikram.shetty.1" }));

    await waitFor(() => expect(router.state.location.search).toEqual({ user: "1" }));
    expect(calls.audit.at(-1)!.searchParams.get("user_id")).toBe("1");
    // The user picker shows them, though the list of people is empty.
    const picker = screen.getByRole("combobox", { name: "User" });
    await waitFor(() =>
      expect(within(picker).getByRole("option", { selected: true })).toHaveTextContent(
        "vikram.shetty.1",
      ),
    );
    expect(within(await table()).getAllByRole("row")).toHaveLength(4);

    await user.selectOptions(picker, "Anyone");
    await waitFor(() => expect(router.state.location.search).toEqual({}));
  });

  it("picks a user from everyone in the log", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    const calls = fakeAdmin({ events: TURN });
    server.use(
      http.get("*/api/v1/admin/audit/users", () =>
        HttpResponse.json([
          { user_id: "7", username: "nikhil.nair.7", last_seen: "2026-12-14T10:00:00Z" },
          { user_id: "1", username: "vikram.shetty.1", last_seen: "2026-12-13T10:00:00Z" },
        ]),
      ),
    );
    const { user, router } = renderApp("/admin/audit");

    const picker = await screen.findByRole("combobox", { name: "User" });
    await screen.findByRole("option", { name: "nikhil.nair.7" });
    expect(
      within(picker)
        .getAllByRole("option")
        .map((option) => option.textContent),
    ).toEqual(["Anyone", "nikhil.nair.7", "vikram.shetty.1"]);

    await user.selectOptions(picker, "vikram.shetty.1");
    await waitFor(() => expect(router.state.location.search).toEqual({ user: "1" }));
    expect(calls.audit.at(-1)!.searchParams.get("user_id")).toBe("1");
  });

  it("says so when the log can’t load, and tries again", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    server.use(
      // A 4xx: the client doesn't retry it, so the notice shows at once.
      http.get("*/api/v1/admin/audit", () =>
        apiError(403, "forbidden", "You don’t have permission to do this."),
      ),
    );
    const { user } = renderApp("/admin/audit");

    const notice = await screen.findByRole("alert");
    expect(notice).toHaveTextContent("The audit log didn’t load");
    expect(notice).toHaveTextContent("You don’t have permission to do this.");
    expect(notice).toHaveTextContent("req-403");

    fakeAdmin({ events: TURN });
    await user.click(within(notice).getByRole("button", { name: "Try again" }));
    expect(within(await table()).getAllByRole("row")).toHaveLength(5);
  });
});
