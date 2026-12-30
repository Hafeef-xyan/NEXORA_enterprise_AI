import { http, HttpResponse } from "msw";

import type { Schema } from "@/lib/api/client";

import { apiError } from "./fake-backend";
import { BRANCHES, ROLES } from "./fixtures";
import { server } from "./server";

type Person = Schema<"Person">;

export const REGIONS = [
  { id: 1, name: "Kerala", branch_ids: [1, 2] },
  { id: 2, name: "South", branch_ids: [3, 4, 5] },
  { id: 3, name: "West", branch_ids: [6] },
];

const LEVELS = [
  { id: "super_admin", label: "Super Admin" },
  { id: "ceo", label: "CEO" },
  { id: "regional_manager", label: "Regional Manager" },
  { id: "branch_manager", label: "Branch Manager" },
  { id: "employee", label: "Employee" },
];

export function person(id: number, username: string, overrides: Partial<Person> = {}): Person {
  return {
    user_id: id,
    username,
    email: `${username}@nexora.test`,
    role: "sales",
    department: "Sales",
    branch: BRANCHES[0]!,
    status: "active",
    last_login_at: "2026-12-10T09:30:00Z",
    password_changed_at: "2026-12-01T09:00:00Z",
    active_sessions: 1,
    invite_expires_at: null,
    locked_until: null,
    access: {
      level: "employee",
      level_label: "Employee",
      is_default: true,
      region_id: null,
      region: null,
      all_branches: false,
      branches: [BRANCHES[0]!],
    },
    suggested_role: null,
    ...overrides,
  };
}

/** The Users API in memory. Actions change the people, like the server. */
export function fakeUsers({
  people = [],
  emailConfigured = true,
}: { people?: Person[]; emailConfigured?: boolean } = {}) {
  const state = people.map((p) => structuredClone(p));
  const calls = { actions: [] as string[], access: [] as unknown[], details: [] as unknown[] };
  const find = (id: string | readonly string[] | undefined) =>
    state.find((p) => String(p.user_id) === String(id));

  server.use(
    http.get("*/api/v1/admin/users", () =>
      HttpResponse.json({ people: state, total: state.length }),
    ),
    http.get("*/api/v1/admin/users/options", () =>
      HttpResponse.json({ levels: LEVELS, roles: ROLES, regions: REGIONS, branches: BRANCHES }),
    ),
    http.post("*/api/v1/admin/users/:id/email", async ({ params, request }) => {
      const target = find(params.id)!;
      const { email } = (await request.json()) as { email: string };
      calls.details.push({ email });
      if (state.some((p) => p !== target && p.email === email)) {
        return apiError(409, "conflict", "Someone else already has this email.");
      }
      target.email = email;
      if (target.status === "invited") target.status = "no_login";
      return HttpResponse.json(target);
    }),
    http.post("*/api/v1/admin/users/:id/role", async ({ params, request }) => {
      const target = find(params.id)!;
      const { role } = (await request.json()) as { role: string };
      calls.details.push({ role });
      target.role = role;
      target.suggested_role = null;
      return HttpResponse.json(target);
    }),
    http.post("*/api/v1/admin/users/:id/:action", ({ params }) => {
      const target = find(params.id);
      if (!target) return apiError(404, "not_found", "No such user.");
      const action = String(params.action);
      calls.actions.push(`${action}:${target.user_id}`);
      if ((action === "invite" || action === "reset-link") && !emailConfigured) {
        return apiError(503, "service_unavailable", "Email isn't set up, so no link can be sent.");
      }
      switch (action) {
        case "invite":
          target.status = "invited";
          target.invite_expires_at = "2026-12-20T18:00:00Z";
          return HttpResponse.json({
            detail: `Invitation sent to ${target.email}.`,
            expires_at: target.invite_expires_at,
          });
        case "reset-link":
          return HttpResponse.json({
            detail: `Reset link sent to ${target.email}.`,
            expires_at: "2026-12-16T18:30:00Z",
          });
        case "disable":
          target.status = "disabled";
          target.active_sessions = 0;
          return HttpResponse.json(target);
        case "enable":
          target.status = "active";
          return HttpResponse.json(target);
        case "unlock":
          target.status = "active";
          target.locked_until = null;
          return HttpResponse.json(target);
        case "sign-out": {
          const ended = target.active_sessions;
          target.active_sessions = 0;
          return HttpResponse.json({ sessions_ended: ended });
        }
        case "access":
          return undefined;
      }
      return apiError(404, "not_found", "Not found.");
    }),
    http.post("*/api/v1/admin/users/:id/access", async ({ params, request }) => {
      const target = find(params.id)!;
      const body = (await request.json()) as {
        level: Person["access"]["level"];
        region_id: number | null;
        branch_ids: number[];
      };
      calls.access.push(body);
      if (body.level === "regional_manager" && body.region_id === null) {
        return apiError(400, "bad_request", "A Regional Manager needs a region.");
      }
      const region = REGIONS.find((r) => r.id === body.region_id) ?? null;
      const all = body.level === "super_admin" || body.level === "ceo";
      const ids = region ? region.branch_ids : body.branch_ids.length ? body.branch_ids : [1];
      target.access = {
        level: body.level,
        level_label: LEVELS.find((l) => l.id === body.level)!.label,
        is_default: false,
        region_id: region?.id ?? null,
        region: region?.name ?? null,
        all_branches: all,
        branches: all ? BRANCHES : BRANCHES.filter((b) => ids.includes(b.id)),
      };
      return HttpResponse.json(target);
    }),
    http.delete("*/api/v1/admin/users/:id/access", ({ params }) => {
      const target = find(params.id)!;
      calls.access.push(null);
      target.access = person(0, "x").access;
      return HttpResponse.json(target);
    }),
  );

  return { calls, people: state };
}

type LinkInfo = Schema<"PasswordLink">;

/** Forgot password and emailed links. `links` maps a token to what it
 * opens; a token not in it is expired or used (410). */
export function fakeLinks({ links = {} }: { links?: Record<string, LinkInfo> } = {}) {
  const calls = { forgot: [] as string[], used: [] as { token: string; password: string }[] };
  const gone = () =>
    apiError(410, "gone", "This link has expired or was already used. Ask for a new one.");

  server.use(
    http.post("*/api/v1/auth/forgot-password", async ({ request }) => {
      const { email } = (await request.json()) as { email: string };
      calls.forgot.push(email);
      return HttpResponse.json(
        {
          detail:
            "If that email belongs to a NEXORA account, a link to reset the password is on its way. It works once, for 30 minutes.",
        },
        { status: 202 },
      );
    }),
    http.post("*/api/v1/auth/password-link", async ({ request }) => {
      const { token } = (await request.json()) as { token: string };
      return links[token] ? HttpResponse.json(links[token]) : gone();
    }),
    http.post("*/api/v1/auth/password-link/use", async ({ request }) => {
      const { token, new_password } = (await request.json()) as {
        token: string;
        new_password: string;
      };
      if (!links[token]) return gone();
      if (new_password.length < 12) {
        return apiError(400, "bad_request", "Password must be at least 12 characters long.");
      }
      calls.used.push({ token, password: new_password });
      delete links[token];
      return new HttpResponse(null, { status: 204 });
    }),
  );
  return calls;
}
