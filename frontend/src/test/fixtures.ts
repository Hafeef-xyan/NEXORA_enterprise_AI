import type { Permission } from "@/features/auth/permissions";
import type { UserProfile } from "@/features/auth/session";

/**
 * The seed roles and their permissions, copied from
 * backend/app/auth/rbac.py ROLE_PERMISSIONS for the per-role tests. The
 * app itself never knows this mapping: it reads permissions from the
 * API.
 */
export const ROLE_PERMISSIONS = {
  admin: [
    "sales:read",
    "finance:read",
    "operations:read",
    "inventory:read",
    "hr:read",
    "knowledge:read",
    "knowledge:restricted",
    "pii:read",
    "data:read",
    "audit:read",
    "users:manage",
    "documents:manage",
  ],
  sales: ["sales:read", "sales:record", "inventory:read", "knowledge:read", "pii:read"],
  fin: ["finance:read", "sales:read", "sales:refund", "knowledge:read"],
  ops: ["operations:read", "inventory:read", "knowledge:read"],
  buyer: ["operations:read", "inventory:read", "knowledge:read", "pii:read"],
  cs: ["sales:read", "knowledge:read", "pii:read"],
  hr: ["hr:read", "employees:manage", "knowledge:read"],
} as const satisfies Record<string, readonly Permission[]>;

export type Role = keyof typeof ROLE_PERMISSIONS;

export const ROLES = Object.keys(ROLE_PERMISSIONS) as Role[];

// A test password for the fake backend only.
export const TEST_PASSWORD = "test-password-123";

/** The seed ERP's branches. */
export const KOCHI = { id: 1, name: "Kochi Main Branch" };

export const BRANCHES = [
  KOCHI,
  { id: 2, name: "Kozhikode Branch" },
  { id: 3, name: "Bengaluru Branch" },
  { id: 4, name: "Chennai Branch" },
  { id: 5, name: "Hyderabad Branch" },
  { id: 6, name: "Mumbai Branch" },
];

export function userWithRole(role: Role, overrides: Partial<UserProfile> = {}): UserProfile {
  return {
    user_id: "7",
    username: `test.${role}.7`,
    email: `${role}@nexora.test`,
    role,
    department: role === "admin" ? "IT" : "Head Office",
    branch_id: 1,
    permissions: [...ROLE_PERMISSIONS[role]].sort(),
    access:
      role === "admin"
        ? {
            level: "super_admin",
            level_label: "Super Admin",
            all_branches: true,
            branches: BRANCHES,
          }
        : {
            level: "employee",
            level_label: "Employee",
            all_branches: false,
            branches: [KOCHI],
          },
    ...overrides,
  };
}

export function accountFor(user: UserProfile) {
  return { username: user.username, password: TEST_PASSWORD, user };
}
