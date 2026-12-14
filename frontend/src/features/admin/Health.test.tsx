import { screen, within } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { fakeAdmin, READY } from "@/test/fake-admin";
import { fakeBackend } from "@/test/fake-backend";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

const rowOf = (name: string) =>
  screen.getByRole("heading", { name, level: 2 }).closest("li") as HTMLElement;

describe("system health", () => {
  it("shows each component with its status, latency and what it reported", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin();
    renderApp("/admin/health");

    expect(await screen.findByText("All 6 components are working")).toBeInTheDocument();
    const names = within(screen.getByRole("list", { name: "Components" }))
      .getAllByRole("heading")
      .map((heading) => heading.textContent);
    expect(names).toEqual([
      "Database",
      "Vector store",
      "Language models",
      "MCP server",
      "Document search",
      "Shared store",
    ]);
    expect(rowOf("Vector store")).toHaveTextContent("pgvector 0.8.6 · 296 document chunks");
    expect(rowOf("Vector store")).toHaveTextContent("9 ms");
    expect(rowOf("MCP server")).toHaveTextContent("20 tools");
    expect(within(rowOf("Database")).getByText("Working")).toBeInTheDocument();
    expect(await screen.findByText("NEXORA Enterprise AI Platform 1.0.0")).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);
  });

  it("names the component that needs attention, from a 503", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin({
      readiness: {
        status: 503,
        body: {
          status: "unavailable",
          components: {
            ...READY.components,
            ollama: { status: "error", reason: "models not installed: qwen3:8b", latency_ms: 12 },
          },
        },
      },
    });
    renderApp("/admin/health");

    expect(await screen.findByRole("alert", {})).toHaveTextContent(
      "One component needs attention: Language models",
    );
    expect(within(rowOf("Language models")).getByText("Not working")).toBeInTheDocument();
    expect(rowOf("Language models")).toHaveTextContent("models not installed: qwen3:8b");
  });

  it("says plainly when the API can’t be reached", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin({ readiness: "network-error" });
    renderApp("/admin/health");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The health check didn’t answer");
    expect(alert).toHaveTextContent("The NEXORA API can’t be reached");
  });
});
