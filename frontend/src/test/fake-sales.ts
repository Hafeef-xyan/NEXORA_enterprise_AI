import { http, HttpResponse } from "msw";

import type { Schema } from "@/lib/api/client";

import { apiError } from "./fake-backend";
import { BRANCHES } from "./fixtures";
import { server } from "./server";

export const TODAY = "2026-12-30";

const CUSTOMERS: Schema<"SaleCustomer">[] = [
  { id: 1, name: "Arjun Menon", phone: "+91-9604460472", email: "arjun@example.com" },
  { id: 2, name: "Aditya Bhat", phone: "+91-8033929266", email: "aditya@example.com" },
];

const PRODUCTS: Schema<"SaleProduct">[] = [
  { id: 1, name: "AsterBook 14 Laptop", sku: "NX0000001", price: 72952, in_stock: 5 },
  { id: 2, name: "Aster Mouse", sku: "NX0000002", price: 999.99, in_stock: 40 },
  { id: 3, name: "Aster Dock", sku: "NX0000003", price: 4500, in_stock: 0 },
];

export function sale(overrides: Partial<Schema<"Sale">> = {}): Schema<"Sale"> {
  return {
    order_id: 7959,
    invoice_id: 7708,
    order_date: TODAY,
    due_date: "2027-01-29",
    branch: BRANCHES[0]!,
    customer: "Arjun Menon",
    total: 1500,
    units: 1,
    invoice_status: "paid",
    recorded_by: "vikram.shetty.1",
    recorded_at: "2026-12-30T08:00:00Z",
    ...overrides,
  };
}

/** The Sales API in memory. `refuse` answers the next sale with a 409. */
export function fakeSales({
  sales = [],
  latest = "2026-12-29",
  refuse,
}: { sales?: Schema<"Sale">[]; latest?: string; refuse?: string } = {}) {
  const state = [...sales];
  const calls = { recorded: [] as Schema<"RecordSaleRequest">[] };
  let refusal = refuse;
  const matches = (value: object, q: string) =>
    JSON.stringify(Object.values(value)).toLowerCase().includes(q.toLowerCase());

  server.use(
    http.get("*/api/v1/sales/options", () =>
      HttpResponse.json({
        branches: BRANCHES.slice(0, 2),
        today: TODAY,
        earliest_date: "2026-11-28",
        latest_sale: latest,
        max_discount_percent: 10,
      }),
    ),
    http.get("*/api/v1/sales/customers", ({ request }) => {
      const q = new URL(request.url).searchParams.get("q")!;
      return HttpResponse.json(CUSTOMERS.filter((customer) => matches(customer, q)));
    }),
    http.get("*/api/v1/sales/products", ({ request }) => {
      const q = new URL(request.url).searchParams.get("q")!;
      return HttpResponse.json(PRODUCTS.filter((product) => matches(product, q)));
    }),
    http.get("*/api/v1/sales", () => HttpResponse.json({ sales: state, total: state.length })),
    http.post("*/api/v1/sales", async ({ request }) => {
      const body = (await request.json()) as Schema<"RecordSaleRequest">;
      calls.recorded.push(body);
      if (refusal) {
        const message = refusal;
        refusal = undefined;
        return apiError(409, "conflict", message);
      }
      const recorded = sale({
        customer: body.new_customer?.name ?? "Arjun Menon",
        total: Number(body.expected_total),
        invoice_status: body.payment_method ? "paid" : "pending",
      });
      state.unshift(recorded);
      return HttpResponse.json(recorded, { status: 201 });
    }),
  );
  return { calls };
}
