import { screen, waitFor, within } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { auditEvent, fakeAdmin, feedbackEntry } from "@/test/fake-admin";
import { fakeBackend } from "@/test/fake-backend";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

import { evalEntry, plainText } from "./feedback";

const RATED = feedbackEntry(12, {
  comment: "It's 24 days for managers.",
  conversation_id: "conv-1",
});

/** The audit trail behind RATED: the turn, its document search, and the rating. */
const EVENTS = [
  auditEvent(29, "knowledge_search", {
    resource: "conv-1",
    created_at: "2026-12-14T01:53:39Z",
    detail: { request_id: "req-turn", query: RATED.question, retrieved_count: 4 },
  }),
  auditEvent(30, "chat", {
    resource: "conv-1",
    created_at: "2026-12-14T01:53:40Z",
    detail: {
      request_id: "req-turn",
      question: RATED.question,
      agents: ["knowledge"],
      strategy: "single",
      agent_status: { knowledge: "completed" },
      duration_ms: 57968,
    },
  }),
  auditEvent(31, "feedback", {
    resource: "conv-1",
    created_at: "2026-12-14T02:00:12Z",
    detail: { message_id: RATED.message_id, rating: "down" },
  }),
];

describe("feedback review", () => {
  it("lists not-helpful answers first, with who rated them and why", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    const calls = fakeAdmin({
      feedback: [RATED, feedbackEntry(11, { rating: "up", question: "Top products in March?" })],
      events: EVENTS,
    });
    const { user, router } = renderApp("/admin/feedback");

    const list = await screen.findByRole("list", { name: "Ratings" });
    const [entry, ...others] = within(list).getAllByRole("listitem");
    expect(others).toHaveLength(0);
    expect(calls.feedback.at(-1)!.searchParams.get("rating")).toBe("down");
    expect(within(entry!).getByRole("link", { name: RATED.question })).toBeInTheDocument();
    expect(
      within(entry!).getByText("Employees get 18 working days a year (Source 2, Page 1)."),
    ).toBeInTheDocument();
    expect(within(entry!).getByText("It's 24 days for managers.")).toBeInTheDocument();
    expect(await within(entry!).findByText(/vikram\.shetty\.1 · Sales/)).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);

    await user.click(screen.getByRole("radio", { name: "Helpful" }));
    expect(await screen.findByRole("link", { name: "Top products in March?" })).toBeInTheDocument();
    expect(router.state.location.search).toEqual({ rating: "up" });

    await user.click(screen.getByRole("radio", { name: "All" }));
    await waitFor(() =>
      expect(
        within(screen.getByRole("list", { name: "Ratings" })).getAllByRole("listitem"),
      ).toHaveLength(2),
    );
  });

  it("traces a rated answer to its chat turn in the audit log", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin({ feedback: [RATED], events: EVENTS });
    const { user, router } = renderApp("/admin/feedback");

    await user.click(await screen.findByRole("link", { name: RATED.question }));

    const panel = await screen.findByRole("dialog", { name: "Not helpful" });
    expect(within(panel).getByText("18 working days")).toBeInTheDocument();
    // The turn, found in the audit log by conversation, user and question.
    expect(await within(panel).findByText("took 58.0 s")).toBeInTheDocument();
    expect(within(panel).getByText(/"agents": \[\s*"knowledge"\s*\]/)).toBeInTheDocument();

    await user.click(within(panel).getByRole("link", { name: "Open this turn in the audit log" }));

    const turn = await screen.findByRole("dialog", { name: "Chat turn" });
    expect(router.state.location.pathname).toBe("/admin/audit");
    expect(router.state.location.search).toEqual({ resource: "conv-1", event: 30 });
    // Wait for the request's other events: until they load, the question
    // appears once (under What happened); after, in the list as well.
    const sameRequest = await within(turn).findByRole("list", { name: "Events in this request" });
    const items = within(sameRequest).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(within(items[0]!).getByRole("link", { name: "Document search" })).toBeInTheDocument();
    expect(within(items[1]!).getByText("(this event)")).toBeInTheDocument();
    expect(
      within(turn)
        .getAllByText(RATED.question)
        .some((element) => element.tagName === "DD"),
    ).toBe(true);
  });

  it("says when the audit log has no turn for a rating", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin({ feedback: [RATED], events: [] });
    renderApp(`/admin/feedback?entry=${RATED.id}`);

    const panel = await screen.findByRole("dialog", { name: "Not helpful" });
    expect(
      await within(panel).findByText(/The audit log has no chat event for this question/),
    ).toBeInTheDocument();
    expect(within(panel).getByText(/"agents": \[\]/)).toBeInTheDocument();
  });

  it("shows which prompts and models wrote the answer, and links its trace", async () => {
    const traced = feedbackEntry(13, {
      versions: {
        prompts: "829161cd9e7c",
        models: { supervisor: "openai/gpt-oss-20b", rag: "openai/gpt-oss-20b" },
        app: "1.1.0",
        // The Supervisor's first model was over its limit.
        used: { supervisor: ["openai/gpt-oss-120b"], rag: ["openai/gpt-oss-20b"] },
        search: null,
        settings: null,
      },
      trace_url: "http://localhost:3100/project/nexora/traces/abc123",
    });
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin({ feedback: [traced], events: [] });
    renderApp(`/admin/feedback?entry=${traced.id}`);

    const panel = await screen.findByRole("dialog", { name: "Not helpful" });
    expect(within(panel).getByText("829161cd9e7c")).toBeInTheDocument();
    expect(within(panel).getByText("1.1.0")).toBeInTheDocument();
    expect(within(panel).getByText("openai/gpt-oss-20b")).toBeInTheDocument();
    expect(within(panel).getByText("supervisor: openai/gpt-oss-120b")).toBeInTheDocument();
    expect(within(panel).getByText("rag: openai/gpt-oss-20b")).toBeInTheDocument();
    expect(within(panel).getByRole("link", { name: "Open the trace in Langfuse" })).toHaveAttribute(
      "href",
      traced.trace_url,
    );
  });

  it("leaves out versions and the trace link for older answers", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin({ feedback: [RATED], events: [] });
    renderApp(`/admin/feedback?entry=${RATED.id}`);

    const panel = await screen.findByRole("dialog", { name: "Not helpful" });
    expect(within(panel).queryByText("Prompt set")).not.toBeInTheDocument();
    expect(
      within(panel).queryByRole("link", { name: "Open the trace in Langfuse" }),
    ).not.toBeInTheDocument();
  });

  it("explains an empty list", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin({ feedback: [] });
    renderApp("/admin/feedback");

    expect(await screen.findByText("No answers marked not helpful")).toBeInTheDocument();
  });
});

describe("feedback helpers", () => {
  it("drafts an eval entry in the routing dataset's shape", () => {
    expect(JSON.parse(evalEntry({ id: 3, question: "Revenue in Kochi?" }, ["sales"]))).toEqual({
      id: "FEEDBACK-3",
      query: "Revenue in Kochi?",
      agents: ["sales"],
    });
  });

  it("flattens an answer's Markdown for the list", () => {
    expect(
      plainText("## Total\n\n| Branch | Revenue |\n| --- | ---: |\n| **Kochi** | 1,200 |"),
    ).toBe("Total Branch Revenue Kochi 1,200");
  });
});
