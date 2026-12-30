/**
 * The Users screen's data: people from /admin/users, their statuses,
 * and the screen's filters (kept in the address, like the audit log).
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { roleLabel } from "@/features/auth/permissions";
import { api, unwrap, type Schema } from "@/lib/api/client";

export type Person = Schema<"Person">;
export type PersonStatus = Person["status"];
export type AccessLevel = Person["access"]["level"];
export type AccessOptions = Schema<"AccessOptions">;

export const STATUSES: readonly PersonStatus[] = [
  "active",
  "invited",
  "no_login",
  "locked",
  "disabled",
  "left",
];

export const STATUS_LABELS: Record<PersonStatus, string> = {
  active: "Active",
  invited: "Invited",
  no_login: "No login",
  locked: "Locked",
  disabled: "Disabled",
  left: "Left",
};

export const LEVEL_HINTS: Record<AccessLevel, string> = {
  super_admin: "Every branch.",
  ceo: "Every branch.",
  regional_manager: "The branches of one region.",
  branch_manager: "One branch: the one picked here, or their own.",
  employee: "The branches picked here, or their own.",
};

const text = z.string().trim().min(1).optional().catch(undefined);

export const usersSearch = z.object({
  // Not trimmed: the box shows it, and a space being typed must stay.
  q: z.string().min(1).optional().catch(undefined),
  status: z
    .enum(STATUSES as [PersonStatus, ...PersonStatus[]])
    .optional()
    .catch(undefined),
  role: text,
  branch: z.coerce.number().int().positive().optional().catch(undefined),
  level: text,
  /** The person open in the side panel. */
  person: z.coerce.number().int().positive().optional().catch(undefined),
});

export type UsersSearch = z.infer<typeof usersSearch>;

/** `role` of someone HR added, until an administrator picks one. */
export const NO_ROLE = "none";

/** "aarav.iyer.63" → "Aarav Iyer". ERP users have no name fields. */
export function displayName(username: string): string {
  const words = username
    .split("@")[0]!
    .split(/[._-]/)
    .filter((word) => word && !/^\d+$/.test(word));
  if (words.length === 0) return username;
  return words.map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(" ");
}

/** "Every branch", "Kerala · 2 branches", "Kochi Main Branch", "No branch". */
export function coverage(access: Person["access"]): string {
  if (access.all_branches) return "Every branch";
  const names = access.branches.map((branch) => branch.name);
  if (access.region)
    return `${access.region} · ${names.length} ${names.length === 1 ? "branch" : "branches"}`;
  if (names.length === 0) return "No branch";
  if (names.length === 1) return names[0]!;
  return `${names.length} branches`;
}

export function matches(person: Person, search: UsersSearch): boolean {
  if (search.status && person.status !== search.status) return false;
  if (search.role && person.role !== search.role) return false;
  if (search.branch && person.branch?.id !== search.branch) return false;
  if (search.level && person.access.level !== search.level) return false;
  if (search.q) {
    const needle = search.q.trim().toLowerCase();
    const haystack = [person.username, person.email, displayName(person.username)]
      .join(" ")
      .toLowerCase();
    if (!haystack.includes(needle)) return false;
  }
  return true;
}

export function hasFilters(search: UsersSearch): boolean {
  return Boolean(search.q || search.status || search.role || search.branch || search.level);
}

export function countByStatus(people: readonly Person[]): Record<PersonStatus, number> {
  const counts = { active: 0, invited: 0, no_login: 0, locked: 0, disabled: 0, left: 0 };
  for (const person of people) counts[person.status] += 1;
  return counts;
}

export function roleOptions(people: readonly Person[]): { value: string; label: string }[] {
  const roles = [...new Set(people.map((person) => person.role))];
  return roles
    .map((role) => ({ value: role, label: roleLabel(role) }))
    .sort((a, b) => a.label.localeCompare(b.label));
}

const dateFormat = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  year: "numeric",
});
const timeFormat = new Intl.DateTimeFormat(undefined, {
  weekday: "short",
  day: "numeric",
  month: "short",
  hour: "numeric",
  minute: "2-digit",
});

export function formatDate(iso: string): string {
  return dateFormat.format(new Date(iso));
}

export function formatMoment(iso: string): string {
  return timeFormat.format(new Date(iso));
}

/** The one line under a status: what it means for this person now. */
export function statusDetail(person: Person): string {
  switch (person.status) {
    case "active":
      return person.last_login_at
        ? `Last signed in ${formatDate(person.last_login_at)}`
        : "Not signed in yet";
    case "invited":
      return person.invite_expires_at
        ? `Invitation open until ${formatMoment(person.invite_expires_at)}`
        : "Invitation sent";
    case "no_login":
      return "Not invited yet";
    case "locked":
      return person.locked_until ? `Locked until ${formatMoment(person.locked_until)}` : "Locked";
    case "disabled":
      return "Can’t sign in";
    case "left":
      return "No longer works here";
  }
}

// --- Queries -------------------------------------------------------------

export const userKeys = {
  all: ["admin", "users"] as const,
  options: ["admin", "users", "options"] as const,
};

/** Everyone, once: filtering happens on screen, so it's instant. The
 * ERP has tens of people per branch, well within one response. */
export function usePeople() {
  return useQuery({
    queryKey: userKeys.all,
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/users", { signal })),
    select: (page) => page.people,
  });
}

export function useAccessOptions() {
  return useQuery({
    queryKey: userKeys.options,
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/users/options", { signal })),
    staleTime: 5 * 60_000,
  });
}

type Action = "invite" | "reset-link" | "disable" | "enable" | "unlock" | "sign-out";

async function runAction(userId: number, action: Action) {
  const params = { params: { path: { user_id: userId } } };
  switch (action) {
    case "invite":
      return unwrap(api.POST("/api/v1/admin/users/{user_id}/invite", params));
    case "reset-link":
      return unwrap(api.POST("/api/v1/admin/users/{user_id}/reset-link", params));
    case "disable":
      return unwrap(api.POST("/api/v1/admin/users/{user_id}/disable", params));
    case "enable":
      return unwrap(api.POST("/api/v1/admin/users/{user_id}/enable", params));
    case "unlock":
      return unwrap(api.POST("/api/v1/admin/users/{user_id}/unlock", params));
    case "sign-out":
      return unwrap(api.POST("/api/v1/admin/users/{user_id}/sign-out", params));
  }
}

/** Any action on a person; afterwards the list is fetched again, so
 * status, sessions and expiry all come from the server. */
export function usePersonAction() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ userId, action }: { userId: number; action: Action }) =>
      runAction(userId, action),
    onSettled: () => queryClient.invalidateQueries({ queryKey: userKeys.all }),
  });
}

/** Put the server's answer in the list, so the screen shows it at once. */
function usePersonUpdate() {
  const queryClient = useQueryClient();
  return (person: Person) =>
    queryClient.setQueryData<Schema<"PeoplePage">>(userKeys.all, (page) =>
      page
        ? { ...page, people: page.people.map((p) => (p.user_id === person.user_id ? person : p)) }
        : page,
    );
}

export function useSetEmail() {
  const onSuccess = usePersonUpdate();
  return useMutation({
    mutationFn: ({ userId, email }: { userId: number; email: string }) =>
      unwrap(
        api.POST("/api/v1/admin/users/{user_id}/email", {
          params: { path: { user_id: userId } },
          body: { email },
        }),
      ),
    onSuccess,
  });
}

export function useSetRole() {
  const onSuccess = usePersonUpdate();
  return useMutation({
    mutationFn: ({ userId, role }: { userId: number; role: string }) =>
      unwrap(
        api.POST("/api/v1/admin/users/{user_id}/role", {
          params: { path: { user_id: userId } },
          body: { role },
        }),
      ),
    onSuccess,
  });
}

export function useSetAccess() {
  const onSuccess = usePersonUpdate();
  return useMutation({
    mutationFn: ({
      userId,
      access,
    }: {
      userId: number;
      access: Schema<"SetAccessRequest"> | null;
    }) =>
      access
        ? unwrap(
            api.POST("/api/v1/admin/users/{user_id}/access", {
              params: { path: { user_id: userId } },
              body: access,
            }),
          )
        : unwrap(
            api.DELETE("/api/v1/admin/users/{user_id}/access", {
              params: { path: { user_id: userId } },
            }),
          ),
    onSuccess,
  });
}
