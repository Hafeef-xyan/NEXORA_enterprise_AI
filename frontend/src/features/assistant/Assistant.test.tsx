import type { Schema } from "@/lib/api/client";
import { screen, waitFor, within } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { apiError, fakeBackend } from "@/test/fake-backend";
import { answerEvent, fakeChat, type Frame } from "@/test/fake-chat";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

const QUESTION = "Compare January 2017 revenue by branch with stock on hand";

const TABLE = [
  "Kochi leads on revenue.",
  "",
  "| Branch | Revenue | Units in stock |",
  "| --- | --- | --- |",
  "| Kochi | ₹ 42.6 L | 1,240 |",
  "| Pune | ₹ 31.2 L | 980 |",
].join("\n");

/** A parallel two-agent run, as the backend streams it. */
const MULTI_AGENT: Frame[] = [
  { event: "conversation", data: { conversation_id: "c-new" } },
  {
    event: "plan",
    data: { strategy: "parallel", agents: ["sales", "inventory"], execution_order: [] },
  },
  { event: "agent", data: { agent: "sales", status: "completed" } },
  { event: "agent", data: { agent: "inventory", status: "completed" } },
  { event: "token", data: { agent: "supervisor", text: "Kochi leads" } },
  answerEvent({
    answer: TABLE,
    agents: ["sales", "inventory"],
    strategy: "parallel",
    agent_status: { sales: "completed", inventory: "completed" },
    duration_ms: 21_400,
  }),
];

const STORED = {
  id: "c1",
  title: "Leave policy",
  messages: [
    { id: null, role: "user", content: "How many leave days do I get?" },
    {
      id: "m1",
      role: "assistant",
      content: "You get **18 days** of earned leave a year.",
      details: {
        agents: ["knowledge"],
        strategy: "single",
        agent_status: { knowledge: "completed" },
        errors: {},
        sources: [
          {
            document_name: "Leave_Policy.pdf",
            source_path: "hr/Leave_Policy.pdf",
            page_number: 2,
            category: "hr",
            passages: [1, 3],
          },
        ],
        duration_ms: 4_200,
        agent_ms: {},
        contact_choice: null,
      },
    },
    { id: null, role: "user", content: "And sick leave?" },
  ],
};

describe("asking a question", () => {
  it("streams a multi-agent answer into a new conversation", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    const chat = fakeChat({ replies: [{ frames: MULTI_AGENT }] });
    const { user, router } = renderApp("/");

    const composer = await screen.findByRole("textbox", { name: "Ask NEXORA" });
    await user.type(composer, QUESTION);
    await user.keyboard("{Enter}");

    // The conversation opens at its own address, with the answer in it.
    const question = await screen.findByRole("heading", { name: QUESTION, level: 2 });
    await waitFor(() => expect(router.state.location.pathname).toBe("/conversations/c-new"));
    expect(chat.asked).toEqual([{ message: QUESTION, conversation_id: null, approve: null }]);

    const turn = question.closest("article")!;
    const table = await within(turn).findByRole("table");
    const revenue = within(table).getByRole("columnheader", { name: "Revenue" });
    expect(revenue).toHaveClass("text-right");
    expect(within(table).getByRole("cell", { name: "Kochi" })).not.toHaveClass("text-right");
    expect(within(table).getByRole("cell", { name: "1,240" })).toHaveClass("tabular-nums");

    // The run trace, opened inline on a narrow screen.
    await user.click(within(turn).getByRole("button", { name: /Sales and Inventory · 21.4 s/ }));
    const trace = within(turn).getByRole("region", { name: "Run trace" });
    expect(within(trace).getByText("Parallel plan · 2 agents")).toBeInTheDocument();
    expect(within(trace).getAllByText(/^done · /)).toHaveLength(2);
    expect(within(trace).getByText("Writing answer")).toBeInTheDocument();
    expect(within(trace).getByText(/No documents used/)).toBeInTheDocument();

    // The rail lists the new conversation.
    const list = screen.getByRole("navigation", { name: "Conversations" });
    expect(await within(list).findByRole("link", { name: QUESTION })).toBeInTheDocument();
  });

  it("says which branches figures cover when access is limited", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    fakeChat();
    renderApp("/");

    expect(
      await screen.findByText("Figures cover Kochi Main Branch only, as your access allows."),
    ).toBeInTheDocument();
  });

  it("says nothing about branches when access covers every branch", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeChat();
    renderApp("/");

    await screen.findByRole("textbox", { name: "Ask NEXORA" });
    expect(screen.queryByText(/Figures cover/)).not.toBeInTheDocument();
  });

  it("offers the HR role its people data and documents", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeChat();
    renderApp("/");

    const composer = await screen.findByRole("textbox", { name: "Ask NEXORA" });
    expect(composer).toHaveAttribute("placeholder", "Ask about people or company documents…");
    const ask = screen.getByRole("region", { name: "What you can ask" });
    expect(within(ask).getByText("Headcount, payroll, attendance and hiring")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /attendance policy, and how many late arrivals/ }),
    ).toBeInTheDocument();
  });

  it("fills the composer from an example question", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeChat();
    const { user } = renderApp("/");

    const ask = await screen.findByRole("region", { name: "What you can ask" });
    const example = within(ask).getAllByRole("button")[0]!;
    await user.click(example);

    expect(screen.getByRole("textbox", { name: "Ask NEXORA" })).toHaveValue(
      example.textContent!.replace(/^“|”$/g, ""),
    );
  });

  it("explains a refusal before the stream opens", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    fakeChat({
      replies: [() => apiError(503, "service_unavailable", "The chat service is not available.")],
    });
    const { user, router } = renderApp("/");

    await user.type(await screen.findByRole("textbox", { name: "Ask NEXORA" }), "Top customers");
    await user.click(screen.getByRole("button", { name: "Send" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The assistant isn’t available right now");
    expect(alert).toHaveTextContent("The chat service is not available.");
    expect(screen.getByRole("textbox", { name: "Ask NEXORA" })).toHaveValue("Top customers");
    expect(router.state.location.pathname).toBe("/");
  });

  it("stops a running answer", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeChat({
      conversations: [{ ...STORED, messages: STORED.messages.slice(0, 2) }],
      replies: [
        {
          frames: [
            { event: "conversation", data: { conversation_id: "c1" } },
            {
              event: "plan",
              data: { strategy: "single", agents: ["knowledge"], execution_order: [] },
            },
          ],
          hold: true,
        },
      ],
    });
    const { user } = renderApp("/conversations/c1");

    await user.type(await screen.findByRole("textbox", { name: "Ask NEXORA" }), "Carry over?");
    await user.keyboard("{Enter}");
    const stop = await screen.findByRole("button", { name: "Stop" });
    // Announced once per change, and shown while nothing is written yet.
    expect(await screen.findAllByText(/Documents is working/)).toHaveLength(2);
    await user.click(stop);

    expect(await screen.findByText("Stopped before an answer was written.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send" })).toBeInTheDocument();
  });

  it("shows a failure the stream reports, with what to do", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeChat({
      conversations: [{ ...STORED, messages: STORED.messages.slice(0, 2) }],
      replies: [
        {
          frames: [
            { event: "conversation", data: { conversation_id: "c1" } },
            { event: "error", data: { message: "The request failed. Please try again." } },
          ],
        },
      ],
    });
    const { user } = renderApp("/conversations/c1");

    await user.type(await screen.findByRole("textbox", { name: "Ask NEXORA" }), "Carry over?");
    await user.keyboard("{Enter}");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("This question wasn’t answered");
    expect(alert).toHaveTextContent("The request failed. Please try again.");
  });
});

describe("a stored conversation", () => {
  it("reopens with its answers, run details and sources", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeChat({ conversations: [STORED] });
    const { user } = renderApp("/conversations/c1");

    const question = await screen.findByRole("heading", {
      name: "How many leave days do I get?",
    });
    const turn = question.closest("article")!;
    expect(within(turn).getByText("18 days")).toBeInTheDocument();

    await user.click(within(turn).getByRole("button", { name: /Documents · 4.2 s/ }));
    const trace = within(turn).getByRole("region", { name: "Run trace" });
    expect(within(trace).getByText("Single agent")).toBeInTheDocument();
    expect(within(trace).getByText("Leave Policy")).toBeInTheDocument();
    expect(within(trace).getByText(/page 2/)).toBeInTheDocument();
    // The "Source N" numbers the answer cites this page by.
    expect(within(trace).getByText(/Sources 1 and 3/)).toBeInTheDocument();

    // A question the server stored without an answer.
    expect(screen.getByText("No answer was saved for this question.")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Leave policy" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("takes feedback on an answer, with an optional comment", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    const chat = fakeChat({ conversations: [STORED] });
    const { user } = renderApp("/conversations/c1");

    await user.click(await screen.findByRole("button", { name: "Not helpful" }));
    const comment = await screen.findByRole("textbox", { name: /What was wrong or missing/ });
    await user.type(comment, "Missing the carry-over rule");
    await user.click(screen.getByRole("button", { name: "Send comment" }));

    expect(await screen.findByText("Thanks for the feedback")).toBeInTheDocument();
    expect(chat.feedback).toEqual([
      { messageId: "m1", rating: "down", comment: null },
      { messageId: "m1", rating: "down", comment: "Missing the carry-over rule" },
    ]);
    expect(screen.getByRole("button", { name: "Not helpful" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("deletes a conversation after confirming", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    const chat = fakeChat({ conversations: [STORED] });
    const { user, router } = renderApp("/conversations/c1");

    await user.click(await screen.findByRole("button", { name: "Conversation actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Delete conversation" }));
    const dialog = await screen.findByRole("dialog", { name: "Delete this conversation?" });
    await user.click(within(dialog).getByRole("button", { name: "Delete conversation" }));

    expect(await screen.findByText("Conversation deleted")).toBeInTheDocument();
    await waitFor(() => expect(router.state.location.pathname).toBe("/"));
    expect(chat.deleted).toEqual(["c1"]);
    expect(screen.queryByRole("link", { name: "Leave policy" })).not.toBeInTheDocument();
  });

  it("says when an answer's figures were checked, and names any that weren't found", async () => {
    fakeBackend({ signedInAs: userWithRole("fin") });
    const details = (grounding: Schema<"AnswerGrounding">) => ({
      agents: ["finance"],
      strategy: "single",
      agent_status: { finance: "completed" },
      errors: {},
      sources: [],
      duration_ms: 3_000,
      agent_ms: {},
      contact_choice: null,
      grounding,
    });
    fakeChat({
      conversations: [
        {
          id: "c9",
          title: "Invoices",
          messages: [
            { id: null, role: "user", content: "Invoice total for March?" },
            {
              id: "m1",
              role: "assistant",
              content: "Invoices came to ₹4,10,000.",
              details: details({
                checked_against: "data",
                grounded: true,
                unsupported_numbers: [],
                unknown_citations: [],
              }),
            },
            { id: null, role: "user", content: "And compared with February?" },
            {
              id: "m2",
              role: "assistant",
              content: "That is 12.5% more, ₹2,900,000 in total.",
              details: details({
                checked_against: "data",
                grounded: false,
                unsupported_numbers: ["12.5", "2,900,000"],
                unknown_citations: [],
              }),
            },
          ],
        },
      ],
    });
    renderApp("/conversations/c9");

    expect(
      await screen.findByText("Figures checked against the data NEXORA read."),
    ).toBeInTheDocument();
    const warning = await screen.findByText("Check these figures before relying on them");
    expect(warning.closest("[role=status]")).toHaveTextContent(
      "12.5 and 2,900,000 aren’t in the data NEXORA read.",
    );
  });

  it("renames a conversation", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeChat({ conversations: [STORED] });
    const { user } = renderApp("/conversations/c1");

    await user.click(await screen.findByRole("button", { name: "Conversation actions" }));
    await user.click(await screen.findByRole("menuitem", { name: "Rename" }));
    const dialog = await screen.findByRole("dialog", { name: "Rename conversation" });
    const name = within(dialog).getByRole("textbox", { name: "Name" });
    expect(name).toHaveValue("Leave policy");

    // An empty name can't be saved.
    await user.clear(name);
    expect(within(dialog).getByRole("button", { name: "Save" })).toBeDisabled();

    await user.type(name, "  Annual   leave  {Enter}");

    expect(await screen.findByText("Conversation renamed")).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Annual leave" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 1, name: "Annual leave" })).toBeInTheDocument();
  });

  it("searches conversations by title and by the questions asked", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeChat({
      conversations: [
        STORED,
        {
          id: "c2",
          title: "Expense claims",
          messages: [{ id: null, role: "user", content: "When are claims paid?" }],
        },
      ],
    });
    const { user } = renderApp("/");
    await screen.findByRole("link", { name: "Leave policy" });

    const box = screen.getByRole("searchbox", { name: "Search conversations" });
    // A word from a question, not a title.
    await user.type(box, "LEAVE DAYS");
    const results = await screen.findByRole("list", { name: "Search results" });
    expect(
      within(results)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["Leave policy"]);
    expect(screen.getByText("1 conversation found")).toHaveAttribute("role", "status");

    await user.clear(box);
    await user.type(box, "nothing like this");
    expect(
      await screen.findByText("No titles or questions match “nothing like this”."),
    ).toBeInTheDocument();

    // Escape clears the search and brings the whole list back.
    await user.keyboard("{Escape}");
    expect(box).toHaveValue("");
    expect(await screen.findByRole("link", { name: "Expense claims" })).toBeInTheDocument();
  });

  it("says plainly when a conversation doesn’t exist", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeChat();
    renderApp("/conversations/nope");

    expect(
      await screen.findByRole("heading", { name: "This conversation doesn’t exist" }),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Start a new conversation" })).toHaveAttribute(
      "href",
      "/",
    );
  });

  it("finds a conversation from Ctrl K", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeChat({ conversations: [STORED] });
    const { user, router } = renderApp("/");
    await screen.findByRole("link", { name: "Leave policy" });

    await user.keyboard("{Control>}k{/Control}");
    const dialog = await screen.findByRole("dialog", { name: "Search NEXORA" });
    await user.type(within(dialog).getByRole("combobox"), "leave");
    await user.keyboard("{Enter}");

    await waitFor(() => expect(router.state.location.pathname).toBe("/conversations/c1"));
  });

  it("has no accessibility violations", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeChat({ conversations: [STORED] });
    renderApp("/conversations/c1");
    await screen.findByRole("heading", { name: "How many leave days do I get?" });

    expect(await axeViolations()).toEqual([]);
  });
});
