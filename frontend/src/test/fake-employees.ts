import { http, HttpResponse } from "msw";

import type { Schema } from "@/lib/api/client";

import { apiError } from "./fake-backend";
import { BRANCHES } from "./fixtures";
import { server } from "./server";

type Employee = Schema<"Employee">;

export const TODAY = "2026-12-30";

const DEPARTMENTS = [
  { id: 10, name: "Sales", branch: BRANCHES[0]! },
  { id: 11, name: "Finance", branch: BRANCHES[0]! },
  { id: 20, name: "Sales", branch: BRANCHES[1]! },
];

export function employee(overrides: Partial<Employee> = {}): Employee {
  return {
    id: 1,
    first_name: "Asha",
    last_name: "Kumar",
    email: "asha.kumar.1@nexora.example",
    username: "asha.kumar.1",
    hire_date: "2024-03-01",
    monthly_salary: 52000,
    department_id: 10,
    department: "Sales",
    branch: BRANCHES[0]!,
    status: "current",
    last_day: null,
    access_ended: false,
    has_sign_in: true,
    is_self: false,
    ...overrides,
  };
}

/** The Employees API in memory. Changes apply to the list, like the server. */
export function fakeEmployees({ employees = [] }: { employees?: Employee[] } = {}) {
  const state = employees.map((e) => structuredClone(e));
  const calls = { added: [] as unknown[], edited: [] as unknown[], departures: [] as unknown[] };
  const find = (id: unknown) => state.find((e) => String(e.id) === String(id));
  const place = (target: Employee, departmentId: number) => {
    const department = DEPARTMENTS.find((d) => d.id === departmentId)!;
    target.department_id = department.id;
    target.department = department.name;
    target.branch = department.branch;
  };

  server.use(
    http.get("*/api/v1/employees/options", () =>
      HttpResponse.json({
        branches: BRANCHES.slice(0, 2),
        departments: DEPARTMENTS,
        today: TODAY,
      }),
    ),
    http.get("*/api/v1/employees", ({ request }) => {
      const query = new URL(request.url).searchParams;
      const q = (query.get("q") ?? "").trim().toLowerCase();
      const status = query.get("status");
      const found = state.filter(
        (e) =>
          (!status || e.status === status) &&
          `${e.first_name} ${e.last_name} ${e.email}`.toLowerCase().includes(q),
      );
      const offset = Number(query.get("offset"));
      return HttpResponse.json({
        employees: found.slice(offset, offset + Number(query.get("limit"))),
        total: found.length,
      });
    }),
    http.get("*/api/v1/employees/:id", ({ params }) => {
      const target = find(params.id);
      return target ? HttpResponse.json(target) : apiError(404, "not_found", "No such employee.");
    }),
    http.post("*/api/v1/employees", async ({ request }) => {
      const body = (await request.json()) as Schema<"AddEmployeeRequest">;
      calls.added.push(body);
      if (state.some((e) => e.email === body.email)) {
        return apiError(409, "conflict", "Someone else already has this email.");
      }
      const added = employee({
        id: 100,
        first_name: body.first_name,
        last_name: body.last_name,
        email: body.email,
        hire_date: body.hire_date,
        monthly_salary: Number(body.monthly_salary),
        has_sign_in: false,
      });
      place(added, body.department_id);
      state.push(added);
      return HttpResponse.json(added, { status: 201 });
    }),
    http.patch("*/api/v1/employees/:id", async ({ params, request }) => {
      const target = find(params.id)!;
      const changes = (await request.json()) as Partial<Employee>;
      calls.edited.push(changes);
      Object.assign(target, changes);
      place(target, target.department_id);
      return HttpResponse.json(target);
    }),
    http.post("*/api/v1/employees/:id/departure", async ({ params, request }) => {
      const target = find(params.id)!;
      const body = (await request.json()) as Schema<"DepartureRequest">;
      calls.departures.push(body);
      target.last_day = body.last_day;
      target.status = body.last_day < TODAY ? "left" : "leaving";
      target.access_ended ||= target.status === "left" || Boolean(body.end_access_now);
      return HttpResponse.json(target);
    }),
    http.delete("*/api/v1/employees/:id/departure", ({ params }) => {
      const target = find(params.id)!;
      calls.departures.push(null);
      Object.assign(target, { last_day: null, status: "current", access_ended: false });
      return HttpResponse.json(target);
    }),
  );
  return { calls, employees: state };
}
