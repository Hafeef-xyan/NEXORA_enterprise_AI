/**
 * Permissions as the backend names them (backend/app/auth/rbac.py).
 * The app only reads them from /auth/me to decide what to offer; the
 * server enforces every rule on its own. Which role has which
 * permission is the backend's business and is not repeated here.
 */
import type { AgentId } from "@/lib/agents";

import type { UserProfile } from "./session";

export type Permission =
  | "sales:read"
  | "sales:record"
  | "sales:refund"
  | "finance:read"
  | "operations:read"
  | "inventory:read"
  | "hr:read"
  | "knowledge:read"
  | "knowledge:restricted"
  | "pii:read"
  | "data:read"
  | "audit:read"
  | "users:manage"
  | "employees:manage"
  | "documents:manage";

export function can(user: Pick<UserProfile, "permissions">, permission: Permission): boolean {
  return user.permissions.includes(permission);
}

/** The permission that opens each agent (rbac.domain_permission). */
export const AGENT_PERMISSION: Record<AgentId, Permission> = {
  sales: "sales:read",
  finance: "finance:read",
  operations: "operations:read",
  inventory: "inventory:read",
  hr: "hr:read",
  knowledge: "knowledge:read",
};

/** What each permission lets a person do, in plain words, in the order
 * the account page lists them. */
export const PERMISSION_DESCRIPTIONS: Record<Permission, string> = {
  "sales:read": "Ask about sales: revenue by branch, orders and top-selling products",
  "sales:record": "Record sales, with their stock, invoice and accounts, and cancel them that day",
  "sales:refund": "Refund goods customers bring back",
  "finance:read": "Ask about finance: invoices, bills, payments and journal entries",
  "operations:read": "Ask about operations: purchase orders, vendors and production",
  "inventory:read": "Ask about inventory: stock by product and warehouse, and stock movements",
  "hr:read": "Ask about people: headcount, payroll and salaries, attendance and hiring",
  "knowledge:read":
    "Search company policies, plus the procedures of each area above you can ask about",
  "knowledge:restricted": "Search documents in folders that are not yet classified",
  "pii:read": "See customer and vendor contact details in answers",
  "data:read": "Browse ERP tables in the data browser",
  "audit:read": "Review the audit log, usage, feedback and system health",
  "users:manage": "Invite people, manage their sign-in, and set their branch access",
  "employees:manage": "Add and edit employees, and record who left",
  "documents:manage": "Upload company documents for search, and remove uploaded ones",
};

/** Known permissions this user holds, in display order. Unknown
 * strings from a newer backend are skipped rather than shown raw. */
export function describedPermissions(user: Pick<UserProfile, "permissions">) {
  return (Object.keys(PERMISSION_DESCRIPTIONS) as Permission[])
    .filter((permission) => can(user, permission))
    .map((permission) => ({ permission, description: PERMISSION_DESCRIPTIONS[permission] }));
}

// Role codes from the ERP users.role column, as people say them.
const ROLE_LABELS: Record<string, string> = {
  admin: "Administrator",
  sales: "Sales",
  fin: "Finance",
  ops: "Operations",
  buyer: "Procurement",
  cs: "Customer service",
  hr: "HR",
  none: "No role yet",
};

export function roleLabel(role: string): string {
  return ROLE_LABELS[role.trim().toLowerCase()] ?? role;
}

/** "Administrator · IT Operations", or just "Finance" when the
 *  department only repeats the role's name. */
export function roleSummary(user: Pick<UserProfile, "role" | "department">): string {
  const role = roleLabel(user.role);
  const department = user.department?.trim();
  if (!department || department.toLowerCase() === role.toLowerCase()) return role;
  return `${role} · ${department}`;
}
