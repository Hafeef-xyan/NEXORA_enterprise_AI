import type { Page, Route } from "@playwright/test";

import type { components } from "../src/lib/api/schema";
import { usageSummary } from "../src/test/fake-usage";

type Schema<Name extends keyof components["schemas"]> = components["schemas"][Name];

/**
 * The NEXORA API, faked in the browser with page.route, for smoke tests
 * of the production build. Typed with the generated API types, so it
 * cannot drift from the backend's shapes unnoticed. A call it does not
 * know is answered 501 and recorded in `unexpected`, which every test
 * checks is empty: no request ever reaches a real server.
 */

const TOKEN = "e2e-access-token";

export const ADMIN: Schema<"UserProfile"> = {
  user_id: "7",
  username: "nikhil.nair.7",
  email: "nikhil.nair.7@nexora.example",
  role: "admin",
  department: "IT Operations",
  branch_id: 1,
  permissions: [
    "audit:read",
    "data:read",
    "finance:read",
    "hr:read",
    "inventory:read",
    "knowledge:read",
    "knowledge:restricted",
    "operations:read",
    "pii:read",
    "sales:read",
    "users:manage",
  ],
  access: {
    level: "super_admin",
    level_label: "Super Admin",
    all_branches: true,
    branches: [
      { id: 1, name: "Kochi Main Branch" },
      { id: 2, name: "Kozhikode Branch" },
      { id: 3, name: "Bengaluru Branch" },
      { id: 4, name: "Chennai Branch" },
      { id: 5, name: "Hyderabad Branch" },
      { id: 6, name: "Mumbai Branch" },
    ],
  },
};

const BRANCHES = ADMIN.access.branches;

function person(
  id: number,
  username: string,
  role: string,
  status: Schema<"Person">["status"],
  branch = BRANCHES[0]!,
): Schema<"Person"> {
  const signedIn = status === "active" || status === "locked";
  return {
    user_id: id,
    username,
    email: `${username}@nexora.example`,
    role,
    department: null,
    branch,
    status,
    last_login_at: signedIn ? "2026-12-12T09:30:00Z" : null,
    password_changed_at: signedIn ? "2026-12-01T09:00:00Z" : null,
    active_sessions: signedIn ? 1 : 0,
    invite_expires_at: status === "invited" ? "2026-12-19T09:30:00Z" : null,
    locked_until: status === "locked" ? "2026-12-16T18:00:00Z" : null,
    access: {
      level: "employee",
      level_label: "Employee",
      is_default: true,
      region_id: null,
      region: null,
      all_branches: false,
      branches: [branch],
    },
    suggested_role: null,
  };
}

const PEOPLE: Schema<"Person">[] = [
  {
    ...person(7, ADMIN.username, "admin", "active"),
    access: {
      level: "super_admin",
      level_label: "Super Admin",
      is_default: true,
      region_id: null,
      region: null,
      all_branches: true,
      branches: BRANCHES,
    },
  },
  {
    ...person(1, "vikram.shetty.1", "sales", "active"),
    access: {
      level: "regional_manager",
      level_label: "Regional Manager",
      is_default: false,
      region_id: 1,
      region: "Kerala",
      all_branches: false,
      branches: BRANCHES.slice(0, 2),
    },
  },
  person(12, "ravi.menon.12", "fin", "invited", BRANCHES[2]),
  person(13, "meera.joseph.13", "ops", "locked", BRANCHES[5]),
  person(14, "aarav.iyer.14", "cs", "no_login", BRANCHES[3]),
  person(15, "zoya.mishra.15", "buyer", "disabled", BRANCHES[4]),
];

const ACCESS_OPTIONS: Schema<"AccessOptions"> = {
  levels: [
    { id: "super_admin", label: "Super Admin" },
    { id: "ceo", label: "CEO" },
    { id: "regional_manager", label: "Regional Manager" },
    { id: "branch_manager", label: "Branch Manager" },
    { id: "employee", label: "Employee" },
  ],
  roles: ["admin", "sales", "fin", "ops", "buyer", "cs", "hr"],
  regions: [
    { id: 1, name: "Kerala", branch_ids: [1, 2] },
    { id: 2, name: "South", branch_ids: [3, 4, 5] },
    { id: 3, name: "West", branch_ids: [6] },
  ],
  branches: BRANCHES,
};

export const HR: Schema<"UserProfile"> = {
  ...ADMIN,
  user_id: "3",
  username: "fathima.joseph.3",
  email: "fathima.joseph.3@nexora.example",
  role: "hr",
  department: "Human Resources",
  permissions: ["employees:manage", "hr:read", "knowledge:read"],
};

export const SELLER: Schema<"UserProfile"> = {
  ...ADMIN,
  user_id: "1",
  username: "vikram.shetty.1",
  email: "vikram.shetty.1@nexora.example",
  role: "sales",
  department: "Sales",
  permissions: ["sales:read", "sales:record", "inventory:read", "knowledge:read", "pii:read"],
};

const SALE: Schema<"Sale"> = {
  order_id: 7959,
  invoice_id: 7708,
  order_date: "2026-12-30",
  due_date: "2027-01-29",
  branch: BRANCHES[0]!,
  customer: "Anjali Menon",
  total: 131313.6,
  units: 2,
  invoice_status: "paid",
  recorded_by: "vikram.shetty.1",
  recorded_at: "2026-12-30T08:00:00Z",
  cancelled: false,
  refunded: 0,
};

/** Both buttons, so one visit checks both; no real role has the two. */
const SALE_DETAIL: Schema<"SaleDetail"> = {
  sale: { ...SALE, refunded: 65656.8 },
  items: [
    {
      product_id: 1,
      name: "AsterBook 14 i5 Laptop",
      unit_price: 72952,
      quantity: 2,
      charged: 131313.6,
      returned: 1,
    },
  ],
  refunds: [
    {
      order_id: 7960,
      day: "2026-12-30",
      amount: 65656.8,
      units: 1,
      reason: "The screen was cracked on arrival",
      restocked: false,
      refunded_by: "akhil.iyer.2",
    },
  ],
  paid: 131313.6,
  payment_method: "UPI",
  cancelled_by: "",
  cancel_reason: null,
  can_cancel: true,
  can_refund: true,
};

const SALE_OPTIONS: Schema<"SaleOptions"> = {
  branches: BRANCHES,
  today: "2026-12-30",
  earliest_date: "2018-07-31",
  latest_sale: "2018-08-31",
  max_discount_percent: 10,
};

const SALE_PRODUCTS: Schema<"SaleProduct">[] = [
  { id: 1, name: "AsterBook 14 i5 Laptop", sku: "NX0000001", price: 72952, in_stock: 58 },
  { id: 2, name: "AsterBook Dock", sku: "NX0000002", price: 4500, in_stock: 0 },
];

const EMPLOYEE: Schema<"Employee"> = {
  id: 1,
  first_name: "Vikram",
  last_name: "Shetty",
  email: "vikram.shetty.1@nexora.example",
  username: "vikram.shetty.1",
  hire_date: "2016-08-12",
  monthly_salary: 48000,
  department_id: 1,
  department: "Sales",
  branch: BRANCHES[0]!,
  status: "current",
  last_day: null,
  access_ended: false,
  has_sign_in: true,
  is_self: false,
};

const EMPLOYEES: Schema<"Employee">[] = [
  EMPLOYEE,
  {
    ...EMPLOYEE,
    id: 2,
    first_name: "Akhil",
    last_name: "Iyer",
    email: "akhil.iyer.2@nexora.example",
    status: "leaving",
    last_day: "2027-01-15",
  },
  {
    ...EMPLOYEE,
    id: 4,
    first_name: "Zoya",
    last_name: "Mishra",
    email: "zoya.mishra.4@nexora.example",
    status: "left",
    last_day: "2026-11-30",
    access_ended: true,
  },
];

const EMPLOYEE_OPTIONS: Schema<"EmployeeOptions"> = {
  branches: BRANCHES,
  departments: BRANCHES.map((branch) => ({ id: branch.id, name: "Sales", branch })),
  today: "2026-12-30",
};

/** A test password for this fake only. */
export const PASSWORD = "e2e-password-123";

const BRIEFING: Schema<"Briefing"> = {
  as_of: "2018-08-31",
  up_to_date: false,
  start_date: "2018-08-01",
  previous_start: "2018-07-01",
  previous_end: "2018-07-31",
  branches_covered: "all branches",
  areas: ["sales", "inventory"],
  figures: [
    { area: "sales", key: "revenue", unit: "inr", value: 19_902_539.72, previous: 16_192_294.11 },
    { area: "sales", key: "orders", unit: "count", value: 315, previous: 294 },
    { area: "inventory", key: "stock_units", unit: "count", value: 81_842 },
  ],
};

const ALERTS: Schema<"Alerts"> = {
  as_of: "2018-08-31",
  up_to_date: false,
  branches_covered: "all branches",
  low_stock_units: 50,
  rules: ["low_stock", "orders_waiting"],
  alerts: [
    {
      rule: "low_stock",
      area: "inventory",
      count: 6,
      amount: null,
      ids: [62, 13, 29, 30, 31, 32],
      records: [
        {
          id: 62,
          name: "Nova X2 Plus Smartphone",
          branch: "Kozhikode Branch",
          quantity: 21,
          days_left: null,
        },
        {
          id: 13,
          name: "NexPro Ultrabook",
          branch: "Kochi Main Branch",
          quantity: 31,
          days_left: 232,
        },
      ],
    },
    {
      rule: "orders_waiting",
      area: "sales",
      count: 1,
      amount: 64_071,
      ids: [7733],
      records: [{ id: 7733, branch: "Chennai Branch", amount: 64_071, day: "2018-08-18" }],
    },
  ],
};

/** What the fake server hears in any recording. */
export const SPOKEN = "How many leave days do I get?";
export const QUESTION = "Compare Kochi and Mumbai revenue with current stock";

const ANSWER = [
  "Kochi leads on revenue; Mumbai holds more stock.",
  "",
  "| Branch | Revenue | Units in stock |",
  "| --- | ---: | ---: |",
  "| Kochi | 1,240 | 310 |",
  "| Mumbai | 980 | 455 |",
].join("\n");

const DETAILS: Schema<"AnswerDetails"> = {
  agents: ["sales", "inventory"],
  strategy: "parallel",
  agent_status: { sales: "completed", inventory: "completed" },
  errors: {},
  sources: [],
  duration_ms: 21_400,
  agent_ms: { sales: 9_800, inventory: 7_300 },
  contact_choice: null,
};

/** The stream of one parallel, two-agent turn, framed as sse-starlette does. */
function multiAgentStream(conversationId: string): string {
  const answer: Schema<"ChatResponse"> = {
    conversation_id: conversationId,
    message_id: "m-e2e",
    answer: ANSWER,
    agents: DETAILS.agents,
    strategy: DETAILS.strategy,
    agent_status: DETAILS.agent_status,
    errors: {},
    needs_clarification: false,
    interrupt: null,
    sources: [],
    duration_ms: DETAILS.duration_ms,
  };
  const frames: [string, unknown][] = [
    ["conversation", { conversation_id: conversationId }],
    ["plan", { strategy: "parallel", agents: ["sales", "inventory"], execution_order: [] }],
    ["agent", { agent: "sales", status: "completed" }],
    ["agent", { agent: "inventory", status: "completed" }],
    ["token", { agent: "supervisor", text: "Kochi leads" }],
    ["answer", answer],
  ];
  return frames
    .map(([event, data]) => `event: ${event}\r\ndata: ${JSON.stringify(data)}\r\n\r\n`)
    .join("");
}

const daysAgo = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();

function chatEvent(id: number, days: number, agents: string[], durationMs: number) {
  return {
    id,
    created_at: daysAgo(days),
    user_id: ADMIN.user_id,
    username: ADMIN.username,
    role: ADMIN.role,
    action: "chat",
    resource: `conv-${id}`,
    status: "success",
    ip_address: null,
    detail: {
      agents,
      agent_status: Object.fromEntries(agents.map((agent) => [agent, "completed"])),
      duration_ms: durationMs,
      access_denied: [],
      error: null,
      request_id: `req-${id}`,
    },
  } satisfies Schema<"AuditEvent">;
}

const AUDIT: Schema<"AuditEvent">[] = [
  chatEvent(6, 0, ["sales", "inventory"], 21_400),
  chatEvent(5, 1, ["finance"], 12_000),
  chatEvent(4, 2, ["knowledge"], 8_500),
  chatEvent(3, 3, ["operations"], 15_200),
  chatEvent(2, 4, ["sales"], 9_800),
  {
    ...chatEvent(1, 5, [], 0),
    action: "login",
    resource: null,
    detail: { identifier: ADMIN.username },
  },
];

const FEEDBACK: Schema<"FeedbackEntry">[] = [
  {
    id: 1,
    rating: "down",
    comment: "The Mumbai figure looks low.",
    question: QUESTION,
    answer: ANSWER,
    user_id: ADMIN.user_id,
    conversation_id: "conv-6",
    message_id: "msg-6",
    created_at: daysAgo(0),
    updated_at: daysAgo(0),
  },
];

const READY = {
  status: "ok",
  components: {
    database: { status: "ok", latency_ms: 4 },
    pgvector: { status: "ok", version: "0.8.6", chunks: 296, latency_ms: 9 },
    ollama: { status: "ok", models: ["qwen2.5:14b-instruct-q4_K_M", "qwen3:8b"], latency_ms: 38 },
    mcp: { status: "ok", tools: 20, latency_ms: 61 },
    rag: { status: "ok", reranker: "BAAI/bge-reranker-v2-m3", latency_ms: 1 },
    redis: { status: "ok", mode: "redis", latency_ms: 1 },
  },
};

const CUSTOMERS = [
  { id: 1, name: "Anjali Menon", city: "Kochi", credit_limit: 250000, is_active: true },
  { id: 2, name: "Rahul Verma", city: "Mumbai", credit_limit: 180000, is_active: true },
  { id: 3, name: "Sneha Pillai", city: "Bengaluru", credit_limit: 90000, is_active: false },
];

interface StoredConversation {
  summary: Schema<"ConversationSummary">;
  messages: Schema<"ConversationMessage">[];
}

export interface FakeApi {
  /** Calls the fake does not know: a test fails if any are made. */
  unexpected: string[];
  /** Questions sent to the chat stream. */
  asked: string[];
}

export async function fakeApi(
  page: Page,
  {
    signedIn = true,
    user = ADMIN,
    newcomer = false,
  }: {
    signedIn?: boolean;
    user?: Schema<"UserProfile">;
    /** Never signed in on this browser: the welcome tour opens. */
    newcomer?: boolean;
  } = {},
): Promise<FakeApi> {
  const state = { signedIn, unexpected: [] as string[], asked: [] as string[] };
  const conversations: StoredConversation[] = [];
  if (!newcomer) {
    await page.addInitScript(
      (id) => localStorage.setItem(`nexora.tour.${id}`, "done"),
      user.user_id,
    );
  }

  const tokens = (): Schema<"TokenResponse"> => ({
    access_token: TOKEN,
    token_type: "bearer",
    expires_in: 900,
    refresh_token: "ignored-by-browser-clients",
    refresh_expires_in: 604_800,
    user,
  });

  const json = (route: Route, body: unknown, status = 200) =>
    route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
  const apiError = (route: Route, status: number, code: string, message: string) =>
    json(route, { error: { code, message, request_id: "req-e2e" } }, status);

  await page.route("**/api/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    const call = `${request.method()} ${path}`;

    // Signing in and out: the refresh cookie is the `signedIn` flag.
    if (call === "POST /api/v1/auth/refresh") {
      return state.signedIn
        ? json(route, tokens())
        : apiError(route, 401, "unauthorized", "No active session.");
    }
    if (call === "POST /api/v1/auth/login") {
      // Form-encoded, as the API's OAuth2 password flow takes it.
      const form = new URLSearchParams(request.postData() ?? "");
      if (form.get("username") !== user.username || form.get("password") !== PASSWORD) {
        return apiError(route, 401, "invalid_credentials", "Wrong username or password.");
      }
      state.signedIn = true;
      return json(route, tokens());
    }
    if (call === "POST /api/v1/auth/logout") {
      state.signedIn = false;
      return route.fulfill({ status: 204 });
    }

    if (request.headers()["authorization"] !== `Bearer ${TOKEN}`) {
      return apiError(route, 401, "unauthorized", "Not authenticated.");
    }

    if (call === "GET /api/v1/sales") {
      const sales = [SALE, { ...SALE, order_id: 7958, invoice_status: "pending" }];
      return json(route, { sales, total: sales.length });
    }
    if (call === "GET /api/v1/sales/7959") return json(route, SALE_DETAIL);
    if (call === "GET /api/v1/sales/options") return json(route, SALE_OPTIONS);
    if (call === "GET /api/v1/sales/products") return json(route, SALE_PRODUCTS);

    if (call === "GET /api/v1/employees") {
      return json(route, { employees: EMPLOYEES, total: EMPLOYEES.length });
    }
    if (call === "GET /api/v1/employees/options") return json(route, EMPLOYEE_OPTIONS);
    const record = EMPLOYEES.find((e) => call === `GET /api/v1/employees/${e.id}`);
    if (record) return json(route, record);

    if (call === "GET /api/v1/speech") {
      return json(route, { available: true, max_seconds: 30 });
    }
    if (call === "POST /api/v1/speech/transcribe") {
      return json(route, { text: SPOKEN });
    }
    if (call === "GET /api/v1/insights/briefing") {
      return json(route, BRIEFING);
    }
    if (call === "GET /api/v1/insights/alerts") {
      return json(route, ALERTS);
    }
    if (call === "GET /api/v1/insights/overview") {
      const months = ["2017-01", "2017-02", "2017-03"];
      return json(route, {
        start_date: url.searchParams.get("start_date"),
        end_date: url.searchParams.get("end_date"),
        branches_covered: "all branches",
        data_span: { first: "2016-08-01", last: "2018-08-31" },
        sales: {
          total_revenue: 195_094_483.15,
          order_count: 3365,
          average_order_value: 57_977.56,
          included_statuses: ["completed", "shipped"],
          by_branch: [
            { branch_name: "Mumbai Branch", revenue: 34_000_000, order_count: 590 },
            { branch_name: "Kochi Main Branch", revenue: 32_000_000, order_count: 560 },
          ],
          by_month: months.map((month, i) => ({
            month,
            revenue: 14e6 + i * 1e6,
            order_count: 270 + i,
          })),
          top_products: [
            { product_name: "AsterBook Ryzen Laptop", units_sold: 81, gross_sales: 6e6 },
          ],
        },
        finance: {
          total_invoiced: 211_993_950.82,
          total_received: 168_341_340.48,
          receivables_outstanding: 43_652_610.34,
          invoice_count: 3654,
          total_billed: 334_299_506.69,
          total_paid: 269_337_088.76,
          payables_outstanding: 64_962_417.93,
          bill_count: 268,
          incoming_payments: 166_084_711.71,
          outgoing_payments: 273_488_145.58,
        },
        operations: {
          purchase_order_count: 288,
          total_procurement_value: 351_416_852.6,
          production_order_count: 28,
          total_planned_quantity: 199,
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
          warehouse_count: 6,
          total_stock_quantity: 81_842,
          estimated_inventory_cost: 1_267_278_212.7,
        },
        hr: {
          employee_count: 72,
          total_monthly_salary: 4_067_995,
          payroll_gross: 31_719_228,
          payroll_net: 29_166_712.76,
          payroll_rule: "payslips whose pay period ends in the range",
          late_arrival_rate_percent: 48.5,
          late_rule: "check-in after 09:30",
          by_month: months.map((month, i) => ({ month, gross_salary: 2.6e6 + i * 1e5 })),
        },
      });
    }

    if (call === "GET /api/v1/admin/audit/users") {
      return json(route, [
        {
          user_id: String(user.user_id),
          username: user.username,
          last_seen: "2026-12-12T09:30:00Z",
        },
      ]);
    }
    if (call === "GET /api/v1/rag/folders") {
      const rules: [string, string, string][] = [
        ["company", "internal", "knowledge:read"],
        ["hr", "internal", "knowledge:read"],
        ["sales", "department", "sales:read"],
        ["inventory", "department", "inventory:read"],
      ];
      return json(
        route,
        rules
          .filter(([, , permission]) => user.permissions.includes(permission))
          .map(([folder, access_level, required_permission]) => ({
            folder,
            access_level,
            required_permission,
          })),
      );
    }
    if (call === "GET /api/v1/conversations") {
      return json(
        route,
        conversations.map((conversation) => conversation.summary),
      );
    }
    const messages = path.match(/^\/api\/v1\/conversations\/([^/]+)\/messages$/);
    if (request.method() === "GET" && messages) {
      const found = conversations.find((entry) => entry.summary.id === messages[1]);
      return found
        ? json(route, found.messages)
        : apiError(route, 404, "not_found", "Conversation not found.");
    }
    if (call === "POST /api/v1/chat/stream") {
      const body = request.postDataJSON() as { message: string; conversation_id: string | null };
      state.asked.push(body.message);
      const id = body.conversation_id ?? "c-e2e";
      const now = new Date().toISOString();
      conversations.unshift({
        summary: { id, title: body.message.slice(0, 80), created_at: now, updated_at: now },
        messages: [
          { id: null, role: "user", content: body.message },
          { id: "m-e2e", role: "assistant", content: ANSWER, details: DETAILS },
        ],
      });
      return route.fulfill({
        status: 200,
        headers: { "Content-Type": "text/event-stream; charset=utf-8" },
        body: multiAgentStream(id),
      });
    }

    if (call === "GET /api/v1/admin/usage/summary") {
      const day = (name: string) => url.searchParams.get(name)!;
      return json(route, usageSummary(AUDIT, FEEDBACK, day("start_date"), day("end_date")));
    }
    if (call === "GET /api/v1/admin/audit") {
      const action = url.searchParams.get("action");
      const offset = Number(url.searchParams.get("offset") ?? 0);
      const limit = Number(url.searchParams.get("limit") ?? 100);
      const matches = AUDIT.filter((event) => !action || event.action === action);
      return json(route, matches.slice(offset, offset + limit));
    }
    if (call === "GET /api/v1/admin/users") {
      return json(route, { people: PEOPLE, total: PEOPLE.length });
    }
    if (call === "GET /api/v1/admin/users/options") return json(route, ACCESS_OPTIONS);
    if (call === "GET /api/v1/admin/feedback") {
      const offset = Number(url.searchParams.get("offset") ?? 0);
      return json(route, offset === 0 ? FEEDBACK : []);
    }
    if (call === "GET /api/v1/health") {
      return json(route, {
        status: "ok",
        service: "NEXORA Enterprise AI Platform",
        version: "1.0.0",
      });
    }
    if (call === "GET /api/v1/health/ready") return json(route, READY);
    if (call === "GET /api/v1/data/tables") {
      return json(route, { count: 1, tables: ["customers"] });
    }
    if (call === "GET /api/v1/data/customers") {
      const columns = url.searchParams.get("columns")?.split(",");
      const rows = CUSTOMERS.map((row) =>
        columns
          ? Object.fromEntries(columns.map((column) => [column, row[column as keyof typeof row]]))
          : row,
      );
      return json(route, { table: "customers", count: rows.length, data: rows });
    }

    state.unexpected.push(call);
    return apiError(route, 501, "not_implemented", `The e2e fake API has no ${call}.`);
  });

  return state;
}
