import { screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";

import { axeViolations } from "@/test/axe";
import { apiError, fakeBackend } from "@/test/fake-backend";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";
import { server } from "@/test/server";

type Reply = (query: string, request: Request) => Response | Promise<Response>;

/** POST /rag/query, answered in turn by `replies` (the last one
 * repeats). Returns the queries the screen sent. */
function fakeSearch(...replies: Reply[]) {
  const queries: string[] = [];
  server.use(
    http.post("*/api/v1/rag/query", async ({ request }) => {
      if (!request.headers.has("Authorization")) {
        return apiError(401, "unauthorized", "Not authenticated.");
      }
      const { query } = (await request.json()) as { query: string };
      queries.push(query);
      const reply = replies[Math.min(queries.length, replies.length) - 1]!;
      return reply(query, request);
    }),
  );
  return queries;
}

const source = (
  document_name: string,
  page_number: number,
  category: string,
  passages: number[] = [1],
) => ({
  document_name,
  source_path: `knowledge_base/${category}/${document_name}`,
  page_number,
  category,
  passages,
});

/** A result as the API sends it. */
function result(query: string, overrides: Record<string, unknown> = {}) {
  return HttpResponse.json({
    query,
    answer: "Employees get **24 days** of annual leave a year (Source 1, Leave Policy page 2).",
    retrieved_count: 3,
    grounding: { grounded: true, unknown_citations: [], unsupported_numbers: [] },
    sources: [
      source("Leave_Policy.pdf", 3, "hr", [1]),
      source("Leave_Policy.pdf", 2, "hr", [2]),
      source("Code_of_Conduct.pdf", 1, "employee_handbook", [3]),
    ],
    ...overrides,
  });
}

const searchBox = () => screen.findByRole("textbox", { name: "Search company documents" });

async function searchFor(user: ReturnType<typeof renderApp>["user"], text: string) {
  await user.type(await searchBox(), text);
  await user.keyboard("{Enter}");
}

describe("document search", () => {
  it("lets an HR user search the company-wide folders", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    const queries = fakeSearch((query) => result(query));
    const { user } = renderApp("/documents");

    expect(await screen.findByRole("heading", { name: "Document search" })).toBeInTheDocument();
    // Which folders are covered comes from the server.
    expect(
      await screen.findByText(/^Searches Company, Employee handbook, HR and IT\./),
    ).toHaveTextContent("Finance, Sales, Inventory and Procurement aren’t included in your role.");

    // An example fills the box; Enter searches.
    await user.click(
      screen.getByRole("button", { name: "“How many days of annual leave do employees get?”" }),
    );
    expect(await searchBox()).toHaveValue("How many days of annual leave do employees get?");
    await user.keyboard("{Enter}");

    const answer = await screen.findByRole("article", {
      name: "How many days of annual leave do employees get?",
    });
    expect(queries).toEqual(["How many days of annual leave do employees get?"]);
    expect(within(answer).getByText("Checked against the sources")).toBeInTheDocument();
    expect(within(answer).getByText("24 days")).toBeInTheDocument();
    expect(within(answer).getByText(/^3 passages · /)).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Answer ready.");

    // Sources grouped by document: pages and "Source N" numbers
    // together, with the folder.
    const sources = within(within(answer).getByRole("region", { name: "Sources" })).getAllByRole(
      "listitem",
    );
    expect(sources.map((item) => item.textContent)).toEqual([
      "Leave PolicyPages 2 and 3 · Sources 1 and 2HR",
      "Code of ConductPage 1 · Source 3Employee handbook",
    ]);
    // The box keeps the question, to refine it.
    expect(await searchBox()).toHaveValue("How many days of annual leave do employees get?");
    expect(await axeViolations()).toEqual([]);
  });

  it("tells a Sales user which folders their search covers", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    fakeSearch((query) =>
      result(query, {
        answer: "Check the order and payment first (Refunds SOP, page 1).",
        sources: [source("Refunds_SOP.pdf", 1, "sales"), source("Returns_SOP.pdf", 2, "sales")],
      }),
    );
    const { user } = renderApp("/documents");

    expect(
      await screen.findByText(
        /^Searches Company, Employee handbook, HR, IT, Sales and Inventory\./,
      ),
    ).toHaveTextContent("Finance and Procurement aren’t included in your role.");
    // Their own departments' procedures come first among the examples.
    expect(
      screen.getByRole("button", { name: "“What is the procedure for customer refunds?”" }),
    ).toBeInTheDocument();

    await searchFor(user, "Refund procedure");
    const sources = await screen.findByRole("region", { name: "Sources" });
    expect(within(sources).getAllByText("Sales")).toHaveLength(2);
    expect(within(sources).getByText("2 documents")).toBeInTheDocument();
  });

  it("names the figures and citations the sources don’t back", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeSearch((query) =>
      result(query, {
        answer: "Employees get 30 days, or 15 after probation (Source 7).",
        grounding: { grounded: false, unknown_citations: [7], unsupported_numbers: ["30", "15"] },
      }),
    );
    const { user } = renderApp("/documents");

    await searchFor(user, "Leave days");

    const answer = await screen.findByRole("article", { name: "Leave days" });
    expect(
      within(answer).getByText("Some of this answer isn’t backed by the sources"),
    ).toBeVisible();
    expect(within(answer).getByText(/Figures not found in the passages/)).toHaveTextContent(
      "Figures not found in the passages: 30, 15",
    );
    expect(within(answer).getByText(/Cites a passage it wasn’t given/)).toHaveTextContent(
      "Source 7",
    );
    expect(within(answer).queryByText("Checked against the sources")).not.toBeInTheDocument();
  });

  it("doesn’t mark an answer that cites nothing as checked", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeSearch((query) =>
      result(query, {
        answer: "The information is not available in the documents you can access.",
      }),
    );
    const { user } = renderApp("/documents");

    await searchFor(user, "Boiling point of mercury");

    const answer = await screen.findByRole("article", { name: "Boiling point of mercury" });
    expect(within(answer).getByText("No source cited")).toBeInTheDocument();
    expect(within(answer).queryByText("Checked against the sources")).not.toBeInTheDocument();
    expect(within(answer).getByRole("region", { name: "Closest matches" })).toHaveTextContent(
      "Found by the search, but the answer doesn’t use them.",
    );
  });

  it("says when nothing in the person’s folders matches", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeSearch((query) =>
      result(query, {
        answer: "I couldn't find this in the company documents you have access to.",
        retrieved_count: 0,
        sources: [],
      }),
    );
    const { user } = renderApp("/documents");

    await searchFor(user, "Quarterly bonus formula");

    expect(
      await screen.findByRole("heading", { name: "Nothing in your folders covers this" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Sources" })).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("No passages matched in your documents.");
  });

  it("stops a search, keeping the question to search again", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    const queries = fakeSearch(
      // The first search runs until the screen stops it.
      async (_query, request) => {
        await new Promise((resolve) => request.signal.addEventListener("abort", resolve));
        return HttpResponse.error();
      },
      (query) => result(query),
    );
    const { user } = renderApp("/documents");

    await searchFor(user, "Leave days");
    expect(await screen.findByRole("region", { name: "Search in progress" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Stop" }));

    expect(await screen.findByText("Search stopped")).toBeInTheDocument();
    expect(await searchBox()).toHaveValue("Leave days");

    await user.click(screen.getByRole("button", { name: "Search again" }));
    expect(await screen.findByRole("article", { name: "Leave days" })).toBeInTheDocument();
    expect(queries).toEqual(["Leave days", "Leave days"]);
  });

  it("keeps the last answer when the person comes back to the screen", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    const queries = fakeSearch((query) => result(query));
    const { user } = renderApp("/documents");

    await searchFor(user, "Leave days");
    await screen.findByRole("article", { name: "Leave days" });

    await user.click(screen.getByRole("link", { name: "New conversation" }));
    await screen.findByRole("textbox", { name: "Ask NEXORA" });
    const nav = screen.getByRole("navigation", { name: "Main" });
    await user.click(within(nav).getByRole("link", { name: "Document search" }));

    expect(await screen.findByRole("article", { name: "Leave days" })).toBeInTheDocument();
    expect(await searchBox()).toHaveValue("Leave days");
    expect(queries).toHaveLength(1);
  });

  it("isn’t open to a role without document access", async () => {
    fakeBackend({ signedInAs: userWithRole("hr", { permissions: [] }) });
    renderApp("/documents");

    expect(
      await screen.findByRole("heading", { name: "Document search isn’t available for your role" }),
    ).toBeInTheDocument();
  });
});

describe("failed searches", () => {
  it("counts down a rate limit before searching again", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeSearch(
      () =>
        apiError(429, "rate_limited", "Too many requests. Please wait a moment and try again.", {
          "Retry-After": "1",
        }),
      (query) => result(query),
    );
    const { user } = renderApp("/documents");

    await searchFor(user, "Leave days");

    expect(await screen.findByText("Please wait a moment")).toBeInTheDocument();
    expect(screen.getByText(/You can search again in 1 second\b/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Search" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Search again" })).toBeDisabled();

    // The wait ends by itself.
    expect(
      await screen.findByText("You can search again now.", {}, { timeout: 3000 }),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Search" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Search again" }));
    expect(await screen.findByRole("article", { name: "Leave days" })).toBeInTheDocument();
  });

  it("says when the search took too long, and searches again", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    const queries = fakeSearch(
      () => apiError(504, "timeout", "The document search took too long. Please try again."),
      (query) => result(query),
    );
    const { user } = renderApp("/documents");

    await searchFor(user, "Leave days");

    expect(await screen.findByText("The search took too long")).toBeInTheDocument();
    expect(
      screen.getByText("The document search took too long. Please try again."),
    ).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Search again" }));
    expect(await screen.findByRole("article", { name: "Leave days" })).toBeInTheDocument();
    expect(queries).toEqual(["Leave days", "Leave days"]);
  });

  it("explains an unavailable service in the server’s words", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeSearch(() =>
      apiError(503, "service_unavailable", "The document search service is not available."),
    );
    const { user } = renderApp("/documents");

    await searchFor(user, "Leave days");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Document search isn’t available right now");
    expect(alert).toHaveTextContent("The document search service is not available.");
  });

  it("keeps internal error text off the screen, with a reference to quote", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeSearch(() => apiError(500, "internal_error", "RAG query failed"));
    const { user } = renderApp("/documents");

    await searchFor(user, "Leave days");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The search failed");
    expect(alert).toHaveTextContent("Something went wrong while searching. Please try again.");
    expect(alert).not.toHaveTextContent("RAG query failed");
    expect(alert).toHaveTextContent("req-500");
  });

  it("says when NEXORA can’t be reached", async () => {
    fakeBackend({ signedInAs: userWithRole("hr") });
    fakeSearch(() => HttpResponse.error());
    const { user } = renderApp("/documents");

    await searchFor(user, "Leave days");

    expect(await screen.findByRole("alert")).toHaveTextContent("Can’t reach NEXORA");
    await waitFor(() => expect(screen.getByRole("button", { name: "Search again" })).toBeEnabled());
  });
});
