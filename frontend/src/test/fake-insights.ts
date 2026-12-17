import { http, HttpResponse } from "msw";

import type { Schema } from "@/lib/api/client";

import { apiError } from "./fake-backend";
import { server } from "./server";

type Insights = Schema<"InsightsOverview">;

const MONTHS = ["2017-01", "2017-02", "2017-03"];

/** Figures for every area; the fake leaves out what the role can't read. */
export function fullInsights(overrides: Partial<Insights> = {}): Insights {
  return {
    start_date: "2017-01-01",
    end_date: "2017-12-31",
    branches_covered: ["Kochi Main Branch", "Mumbai Branch"],
    data_span: { first: "2016-08-01", last: "2018-08-31" },
    sales: {
      total_revenue: 65_181_882.2,
      order_count: 1129,
      average_order_value: 57_734.17,
      included_statuses: ["completed", "shipped"],
      by_branch: [
        { branch_name: "Mumbai Branch", revenue: 32_600_000, order_count: 560 },
        { branch_name: "Kochi Main Branch", revenue: 32_581_882.2, order_count: 569 },
      ],
      by_month: MONTHS.map((month, index) => ({
        month,
        revenue: [4_700_000, 5_100_000, 7_316_000][index]!,
        order_count: [80, 90, 120][index]!,
      })),
      top_products: [
        { product_name: "AsterBook Ryzen Laptop", units_sold: 81, gross_sales: 6_000_000 },
        { product_name: "Core Wireless Mouse", units_sold: 66, gross_sales: 66_000 },
      ],
    },
    finance: {
      total_invoiced: 71_125_127.54,
      total_received: 56_625_257.54,
      receivables_outstanding: 14_499_870,
      invoice_count: 1231,
      total_billed: 112_584_574.91,
      total_paid: 89_815_018.34,
      payables_outstanding: 22_769_556.57,
      bill_count: 90,
      incoming_payments: 55_446_484.81,
      outgoing_payments: 96_454_271.98,
    },
    operations: {
      purchase_order_count: 96,
      total_procurement_value: 120_000_000,
      production_order_count: 9,
      total_planned_quantity: 60,
      production_rule: "production orders that start in the period",
      top_vendors: [
        {
          vendor_name: "SmartSource Distributors",
          purchase_order_count: 5,
          total_procurement_value: 10_951_221.98,
        },
      ],
    },
    inventory: {
      as_of: "current",
      product_count: 90,
      warehouse_count: 2,
      total_stock_quantity: 27_000,
      estimated_inventory_cost: 420_000_000,
    },
    hr: {
      employee_count: 24,
      total_monthly_salary: 1_350_000,
      payroll_gross: 10_946_862,
      payroll_net: 10_100_379.14,
      payroll_rule: "payslips whose pay period ends in the range",
      late_arrival_rate_percent: 49.1,
      late_rule: "check-in after 09:30",
      by_month: MONTHS.map((month, index) => ({
        month,
        gross_salary: [804_697, 810_000, 1_090_000][index]!,
      })),
    },
    ...overrides,
  };
}

const SECTION_PERMISSION = {
  sales: "sales:read",
  finance: "finance:read",
  operations: "operations:read",
  inventory: "inventory:read",
  hr: "hr:read",
} as const;

/** GET /insights/overview: records each period asked for, and answers
 * with only the sections the given permissions open. */
export function fakeInsights({
  permissions,
  respond = () => fullInsights(),
  fail = false,
}: {
  permissions: readonly string[];
  respond?: (start: string, end: string) => Insights;
  fail?: boolean;
}) {
  const calls: { start: string; end: string }[] = [];
  server.use(
    http.get("*/api/v1/insights/overview", ({ request }) => {
      const url = new URL(request.url);
      const start = url.searchParams.get("start_date")!;
      const end = url.searchParams.get("end_date")!;
      calls.push({ start, end });
      if (fail) return apiError(500, "internal_error", "Something went wrong on our side.");
      const body: Insights = { ...respond(start, end), start_date: start, end_date: end };
      for (const [section, permission] of Object.entries(SECTION_PERMISSION)) {
        if (!permissions.includes(permission))
          body[section as keyof typeof SECTION_PERMISSION] = null;
      }
      return HttpResponse.json(body);
    }),
  );
  return calls;
}
