/**
 * The user's branch access, from /auth/me (backend
 * app/auth/branch_access.py). The server limits every answer and figure
 * to these branches; the app only describes it.
 */
import { listJoin } from "@/features/assistant/format";

import type { UserProfile } from "./session";

export type BranchAccess = UserProfile["access"];

/** "Regional Manager · Kerala", or the level alone. */
export function levelSummary(access: BranchAccess): string {
  return access.region ? `${access.level_label} · ${access.region}` : access.level_label;
}

/** The branches in a sentence: "every branch", "no branch" or names. */
export function branchSummary(access: BranchAccess): string {
  if (access.all_branches) return "every branch";
  if (access.branches.length === 0) return "no branch";
  return listJoin(access.branches.map((branch) => branch.name));
}

/** True when answers cover only some branches, so the app should say so. */
export function isLimited(access: BranchAccess): boolean {
  return !access.all_branches;
}

/** The name of a branch the profile mentions, if the access lists it. */
export function branchName(access: BranchAccess, id: number | null): string | null {
  if (id === null) return null;
  return access.branches.find((branch) => branch.id === id)?.name ?? null;
}
