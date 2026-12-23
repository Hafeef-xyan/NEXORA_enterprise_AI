import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse } from "msw";

import { axeViolations } from "@/test/axe";
import { apiError, fakeBackend } from "@/test/fake-backend";
import { answerEvent, fakeChat, type Frame } from "@/test/fake-chat";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

const CONFIRM_MESSAGE =
  "This answer contains personal contact details (emails or phone numbers). Do you want to see them? Reply yes or no.";

const conversationEvent = (id = "c-new"): Frame => ({
  event: "conversation",
  data: { conversation_id: id },
});
const salesPlan: Frame = {
  event: "plan",
  data: { strategy: "single", agents: ["sales"], execution_order: [] },
};
const salesDone: Frame = { event: "agent", data: { agent: "sales", status: "completed" } };

/** A conversation whose last question waits on a contact-details choice
 * made elsewhere: the server stored the question, not the answer. */
const WAITING = {
  id: "c1",
  title: "Top customer contacts",
  messages: [
    { id: null, role: "user", content: "Who is our top customer and how do I reach them?" },
  ],
};

/** The same conversation as the server reports it: the answer, not
 * stored yet, waits on the contact-details choice. */
const WAITING_WITH_PREVIEW = {
  ...WAITING,
  messages: [
    ...WAITING.messages,
    {
      id: null,
      role: "assistant",
      content: "Malabar Traders: ••••@•••• , +91 ••••• •••••",
      details: {
        agents: ["sales"],
        strategy: "single",
        agent_status: { sales: "completed" },
        errors: {},
        sources: [],
        duration_ms: 8_000,
        agent_ms: {},
        contact_choice: null,
      },
      pending: { type: "confirm_sensitive" as const, message: CONFIRM_MESSAGE },
    },
  ],
};

async function ask(user: ReturnType<typeof renderApp>["user"], text: string) {
  await user.type(await screen.findByRole("textbox", { name: "Ask NEXORA" }), text);
  await user.keyboard("{Enter}");
}

describe("a clarifying question", () => {
  it("asks for the detail, and the reply continues the question", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    const chat = fakeChat({
      replies: [
        {
          frames: [
            conversationEvent(),
            answerEvent({
              message_id: null,
              answer: "Which period do you mean: January 2017 or the whole year?",
              needs_clarification: true,
              interrupt: {
                type: "clarification",
                message: "Which period do you mean: January 2017 or the whole year?",
              },
            }),
          ],
        },
        {
          frames: [
            conversationEvent(),
            salesPlan,
            salesDone,
            answerEvent({
              message_id: "m2",
              answer: "Kochi earned ₹ 26.8 L in January 2017.",
              agents: ["sales"],
              strategy: "single",
              agent_status: { sales: "completed" },
            }),
          ],
        },
      ],
    });
    const { user } = renderApp("/");

    await ask(user, "Kochi revenue");

    const card = await screen.findByRole("region", { name: "NEXORA needs one more detail" });
    expect(card).toHaveTextContent("Which period do you mean");
    const composer = screen.getByRole("textbox", { name: "Ask NEXORA" });
    expect(composer).toHaveAttribute("placeholder", "Your reply…");

    await user.click(within(card).getByRole("button", { name: "Reply" }));
    expect(composer).toHaveFocus();
    await user.type(composer, "January 2017");
    await user.keyboard("{Enter}");

    const reply = await screen.findByRole("heading", { name: "January 2017", level: 2 });
    const turn = reply.closest("article")!;
    expect(within(turn).getByText(/^Your reply/)).toBeInTheDocument();
    expect(await within(turn).findByText(/Kochi earned/)).toBeInTheDocument();
    expect(chat.asked.at(-1)).toEqual({
      message: "January 2017",
      conversation_id: "c-new",
      approve: null,
    });
    // Answered: the card no longer asks for a reply.
    expect(screen.queryByRole("button", { name: "Reply" })).not.toBeInTheDocument();
  });
});

describe("a reopened clarifying question", () => {
  it("still asks for the reply", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    fakeChat({
      conversations: [
        {
          id: "c1",
          title: "Kochi revenue",
          messages: [
            { id: null, role: "user", content: "Kochi revenue" },
            {
              id: "a1",
              role: "assistant",
              content: "Which period do you mean: January 2017 or the whole year?",
              details: null,
              pending: {
                type: "clarification",
                message: "Which period do you mean: January 2017 or the whole year?",
              },
            },
          ],
        },
      ],
    });
    const { user } = renderApp("/conversations/c1");

    const card = await screen.findByRole("region", { name: "NEXORA needs one more detail" });
    expect(card).toHaveTextContent("Which period do you mean");
    const composer = screen.getByRole("textbox", { name: "Ask NEXORA" });
    expect(composer).toHaveAttribute("placeholder", "Your reply…");
    await user.click(within(card).getByRole("button", { name: "Reply" }));
    expect(composer).toHaveFocus();
  });
});

describe("contact details", () => {
  it("shows them only after the person chooses to", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    const chat = fakeChat({
      replies: [
        {
          frames: [
            conversationEvent(),
            salesPlan,
            salesDone,
            answerEvent({
              message_id: null,
              answer: "Malabar Traders: ••••@•••• , +91 ••••• •••••",
              agents: ["sales"],
              strategy: "single",
              agent_status: { sales: "completed" },
              interrupt: { type: "confirm_sensitive", message: CONFIRM_MESSAGE },
              duration_ms: 8_000,
            }),
          ],
        },
        {
          frames: [
            conversationEvent(),
            answerEvent({
              message_id: "m1",
              answer: "Malabar Traders: orders@malabar.example, +91 98470 12345",
              agents: ["sales"],
              strategy: "single",
              agent_status: { sales: "completed" },
              // The server's time for the whole answer, before and after the choice.
              duration_ms: 8_300,
            }),
          ],
        },
      ],
    });
    const { user } = renderApp("/");

    await ask(user, "Top customer contact");

    const card = await screen.findByRole("region", {
      name: "This answer includes personal contact details",
    });
    expect(screen.getByText(/••••@••••/)).toBeInTheDocument();
    // No rating until the answer is final.
    expect(screen.queryByRole("button", { name: "Helpful" })).not.toBeInTheDocument();

    await user.click(within(card).getByRole("button", { name: "Show contact details" }));

    expect(await screen.findByText(/orders@malabar.example/)).toBeInTheDocument();
    expect(screen.getByText("Contact details shown at your request.")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: /personal contact details/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Helpful" })).toBeInTheDocument();
    // One turn, timed end to end.
    expect(screen.getAllByRole("article")).toHaveLength(1);
    expect(screen.getByRole("button", { name: /Sales · 8.3 s/ })).toBeInTheDocument();
    expect(chat.asked.at(-1)).toEqual({ message: "yes", conversation_id: "c-new", approve: true });
  });

  it("offers the choice in place when the server says a question is waiting", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    const chat = fakeChat({
      conversations: [WAITING],
      replies: [
        () => apiError(409, "conflict", CONFIRM_MESSAGE),
        {
          frames: [
            conversationEvent("c1"),
            answerEvent({
              conversation_id: "c1",
              message_id: "m1",
              answer: "Malabar Traders: ••••@•••• , +91 ••••• •••••",
              agents: ["sales"],
              strategy: "single",
              agent_status: { sales: "completed" },
            }),
          ],
        },
      ],
    });
    const { user } = renderApp("/conversations/c1");

    await ask(user, "Top customers in Pune");

    expect(await screen.findByText("Finish the answer above first")).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Ask NEXORA" })).toHaveValue(
      "Top customers in Pune",
    );
    // Nothing was stored for the refused message.
    expect(screen.getAllByRole("article")).toHaveLength(1);

    const question = screen.getByRole("heading", { name: WAITING.messages[0]!.content });
    const turn = question.closest("article")!;
    await user.click(within(turn).getByRole("button", { name: "Keep hidden" }));

    expect(await within(turn).findByText(/Malabar Traders/)).toBeInTheDocument();
    expect(
      within(turn).getByText("Contact details kept hidden, as you chose."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Finish the answer above first")).toBeNull();
    expect(chat.asked.at(-1)).toEqual({ message: "no", conversation_id: "c1", approve: false });
    expect(screen.getAllByRole("article")).toHaveLength(1);
  });

  it("asking a waiting question again offers the choice, leaving the composer alone", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    fakeChat({
      conversations: [WAITING],
      replies: [() => apiError(409, "conflict", CONFIRM_MESSAGE)],
    });
    const { user } = renderApp("/conversations/c1");
    const composer = await screen.findByRole("textbox", { name: "Ask NEXORA" });
    await user.type(composer, "Also Pune");

    await user.click(await screen.findByRole("button", { name: "Ask again" }));

    expect(
      await screen.findByRole("region", { name: "This answer includes personal contact details" }),
    ).toBeInTheDocument();
    // The card says it all: no notice, no copy of the question, and the
    // half-typed message is still there.
    expect(screen.queryByText("Finish the answer above first")).toBeNull();
    expect(composer).toHaveValue("Also Pune");
    expect(screen.getAllByRole("article")).toHaveLength(1);
  });

  it("reopens a conversation still waiting on the choice, as it was left", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    const chat = fakeChat({
      conversations: [WAITING_WITH_PREVIEW],
      replies: [
        {
          frames: [
            conversationEvent("c1"),
            answerEvent({
              conversation_id: "c1",
              message_id: "m1",
              answer: "Malabar Traders: orders@malabar.example, +91 98470 12345",
              agents: ["sales"],
              strategy: "single",
              agent_status: { sales: "completed" },
              duration_ms: 8_300,
            }),
          ],
        },
      ],
    });
    const { user } = renderApp("/conversations/c1");

    // Nothing sent yet: the preview, its trace and the choice are back.
    const card = await screen.findByRole("region", {
      name: "This answer includes personal contact details",
    });
    expect(screen.getByText(/••••@••••/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Sales · 8.0 s/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Helpful" })).not.toBeInTheDocument();
    expect(chat.asked).toEqual([]);

    await user.click(within(card).getByRole("button", { name: "Show contact details" }));

    expect(await screen.findByText(/orders@malabar.example/)).toBeInTheDocument();
    expect(screen.getByText("Contact details shown at your request.")).toBeInTheDocument();
    expect(screen.getAllByRole("article")).toHaveLength(1);
    expect(screen.getByRole("button", { name: /Sales · 8.3 s/ })).toBeInTheDocument();
    expect(chat.asked).toEqual([{ message: "yes", conversation_id: "c1", approve: true }]);
  });

  it("has no accessibility violations while waiting", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    fakeChat({
      conversations: [WAITING],
      replies: [() => apiError(409, "conflict", CONFIRM_MESSAGE)],
    });
    const { user } = renderApp("/conversations/c1");
    await ask(user, "Top customers in Pune");
    await screen.findByRole("region", { name: "This answer includes personal contact details" });

    expect(await axeViolations()).toEqual([]);
  });
});

describe("failures", () => {
  it("counts down a rate limit, keeping the question", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    fakeChat({
      conversations: [WAITING],
      replies: [
        () =>
          apiError(429, "rate_limited", "Too many requests. Please wait a moment and try again.", {
            "Retry-After": "1",
          }),
      ],
    });
    const { user } = renderApp("/conversations/c1");

    await ask(user, "Pune revenue");

    const notice = await screen.findByText("Please wait a moment");
    expect(screen.getByText(/You can ask again in 1 second\b/)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Ask NEXORA" })).toHaveValue("Pune revenue");
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();

    // The wait ends by itself.
    await waitFor(() => expect(notice).not.toBeInTheDocument(), { timeout: 3000 });
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("counts down when every model slot is taken, keeping the question", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    fakeChat({
      conversations: [WAITING],
      replies: [
        () =>
          apiError(503, "busy", "NEXORA is answering as many questions as it can right now.", {
            "Retry-After": "1",
          }),
      ],
    });
    const { user } = renderApp("/conversations/c1");

    await ask(user, "Pune revenue");

    const notice = await screen.findByText("NEXORA is busy");
    expect(screen.getByText(/Many people are asking questions right now/)).toBeInTheDocument();
    expect(screen.getByText(/You can ask again in 1 second\b/)).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: "Ask NEXORA" })).toHaveValue("Pune revenue");
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();

    await waitFor(() => expect(notice).not.toBeInTheDocument(), { timeout: 3000 });
    expect(screen.getByRole("button", { name: "Send" })).toBeEnabled();
  });

  it("keeps the question when NEXORA can’t be reached", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    fakeChat({ replies: [() => HttpResponse.error()] });
    const { user, router } = renderApp("/");

    await ask(user, "Pune revenue");

    expect(await screen.findByRole("alert")).toHaveTextContent("Can’t reach NEXORA");
    expect(screen.getByRole("textbox", { name: "Ask NEXORA" })).toHaveValue("Pune revenue");
    expect(router.state.location.pathname).toBe("/");
  });

  it("says when an answer took too long, and asks again", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    const chat = fakeChat({
      conversations: [{ ...WAITING, messages: [] }],
      replies: [
        {
          frames: [
            conversationEvent("c1"),
            salesPlan,
            { event: "error", data: { message: "The request did not finish within 600 seconds." } },
          ],
        },
        {
          frames: [
            conversationEvent("c1"),
            answerEvent({ conversation_id: "c1", message_id: "m3", answer: "₹ 31.2 L." }),
          ],
        },
      ],
    });
    const { user } = renderApp("/conversations/c1");

    await ask(user, "Pune revenue");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("NEXORA took too long to answer");
    expect(alert).toHaveTextContent("The request did not finish within 600 seconds.");

    await user.click(within(alert).getByRole("button", { name: "Ask again" }));

    expect(await screen.findByText("₹ 31.2 L.")).toBeInTheDocument();
    expect(chat.asked.map((entry) => entry.message)).toEqual(["Pune revenue", "Pune revenue"]);
  });

  it("names the agents that didn’t finish and what is complete", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeChat({
      replies: [
        {
          frames: [
            conversationEvent(),
            {
              event: "plan",
              data: {
                strategy: "parallel",
                agents: ["finance", "operations"],
                execution_order: [],
              },
            },
            { event: "agent", data: { agent: "finance", status: "completed" } },
            {
              event: "agent",
              data: {
                agent: "operations",
                status: "failed",
                error: "The agent took too long to respond.",
              },
            },
            answerEvent({
              message_id: "m1",
              answer: "Finance figures for Q1 are below.",
              agents: ["finance", "operations"],
              strategy: "parallel",
              agent_status: { finance: "completed", operations: "failed" },
              errors: { operations: "The agent took too long to respond." },
            }),
          ],
        },
      ],
    });
    const { user } = renderApp("/");

    await ask(user, "Q1 margins and open purchase orders");

    const notice = await screen.findByText("Part of this answer is missing");
    const box = notice.closest("[role=status]") as HTMLElement;
    expect(box).toHaveTextContent("Operations didn’t finish: The agent took too long to respond.");
    expect(box).toHaveTextContent("The Finance part is complete.");
    expect(within(box).getByRole("button", { name: "Ask again" })).toBeInTheDocument();
  });
});
