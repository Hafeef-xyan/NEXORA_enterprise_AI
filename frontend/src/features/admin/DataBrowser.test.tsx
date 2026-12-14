import { screen, waitFor, within } from "@testing-library/react";
import { http } from "msw";

import { axeViolations } from "@/test/axe";
import { fakeAdmin } from "@/test/fake-admin";
import { apiError, fakeBackend } from "@/test/fake-backend";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";
import { server } from "@/test/server";

const ORDERS = Array.from({ length: 60 }, (_, index) => ({
  id: index + 1,
  customer_id: 100 + index,
  status: index % 3 === 0 ? "pending" : "completed",
  order_date: `2016-08-${String((index % 28) + 1).padStart(2, "0")}`,
  total_amount: 1000 + index * 10.5,
  notes: null,
}));

const TABLES = { sales_orders: ORDERS, branches: [{ id: 1, name: "Kochi" }] };

const dataTable = () => screen.findByRole("table", { name: /^sales_orders, rows/ });

describe("data browser", () => {
  it("reads a table a page at a time, with columns and filters in the address", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    const calls = fakeAdmin({ tables: TABLES });
    const { user, router } = renderApp("/admin/data");

    expect(await screen.findByText("Every read is recorded")).toBeInTheDocument();
    const tables = await screen.findByRole("navigation", { name: "Tables" });
    expect(
      within(tables)
        .getAllByRole("link")
        .map((link) => link.textContent),
    ).toEqual(["branches", "sales_orders"]);

    await user.click(within(tables).getByRole("link", { name: "sales_orders" }));
    const first = await dataTable();
    expect(
      within(first)
        .getAllByRole("columnheader")
        .map((th) => th.textContent),
    ).toEqual(["id", "customer_id", "status", "order_date", "total_amount", "notes"]);
    expect(within(first).getAllByRole("row")).toHaveLength(51);
    // Numbers as stored, not formatted: 1,050.5 would misread an id.
    expect(within(within(first).getAllByRole("row")[6]!).getByText("1052.5")).toBeInTheDocument();
    expect(screen.getByText("Rows 1 to 50")).toBeInTheDocument();
    // One read so far: the columns came with the page.
    expect(calls.reads).toHaveLength(1);

    await user.click(screen.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Rows 51 to 60")).toBeInTheDocument();
    expect(calls.reads.at(-1)!.searchParams.get("offset")).toBe("50");
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();

    // Filter: the value goes to the API as typed.
    await user.selectOptions(screen.getByRole("combobox", { name: "Where" }), "status");
    await user.type(screen.getByRole("textbox", { name: "Equals" }), "pending");
    await user.click(screen.getByRole("button", { name: "Add filter" }));
    expect(await screen.findByText("Rows 1 to 20")).toBeInTheDocument();
    expect(JSON.parse(calls.reads.at(-1)!.searchParams.get("filters")!)).toEqual({
      status: "pending",
    });
    expect(router.state.location.search).toEqual({
      table: "sales_orders",
      where: { status: "pending" },
    });

    // Columns: fewer of them, asked of the API.
    await user.click(screen.getByText("Columns"));
    await user.click(screen.getByRole("checkbox", { name: "notes" }));
    await user.click(screen.getByRole("checkbox", { name: "customer_id" }));
    await waitFor(() =>
      expect(calls.reads.at(-1)!.searchParams.get("columns")).toBe(
        "id,status,order_date,total_amount",
      ),
    );
    expect(screen.getByText("4 of 6")).toBeInTheDocument();
    expect(await axeViolations()).toEqual([]);

    await user.click(screen.getByRole("button", { name: "Remove the filter on status" }));
    expect(await screen.findByText("Rows 1 to 50")).toBeInTheDocument();
  });

  it("shows the API’s reason when a filter can’t be applied", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin({ tables: TABLES });
    server.use(
      http.get("*/api/v1/data/sales_orders", ({ request }) =>
        new URL(request.url).searchParams.has("filters")
          ? apiError(400, "bad_request", "Filter value for order_date must be a date (YYYY-MM-DD)")
          : undefined,
      ),
    );
    renderApp('/admin/data?table=sales_orders&where={"order_date":"someday"}');

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The table can’t be read this way");
    expect(alert).toHaveTextContent("Filter value for order_date must be a date (YYYY-MM-DD)");
    expect(screen.getByRole("list", { name: "Filters" })).toHaveTextContent("order_date=someday");
  });

  it("asks to choose a table first", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    fakeAdmin({ tables: TABLES });
    renderApp("/admin/data");

    expect(await screen.findByText("2 tables. Pick one to read its rows.")).toBeInTheDocument();
  });
});
