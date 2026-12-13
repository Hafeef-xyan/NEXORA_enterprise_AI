/**
 * Every place in the app, once. The rail, the command menu and the
 * route guards all read this list, so a screen is offered exactly when
 * its route would let the user in.
 */
import {
  Activity,
  ChartColumn,
  Database,
  FileSearch,
  MessagesSquare,
  ScrollText,
  ThumbsUp,
  UserRound,
  type LucideIcon,
} from "lucide-react";

import { can, type Permission } from "@/features/auth/permissions";
import type { UserProfile } from "@/features/auth/session";

export type NavSection = "workspace" | "admin" | "account";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  section: NavSection;
  /** Needed to open the screen; absent means everyone signed in. */
  permission?: Permission;
  /** Extra words the command menu matches on. */
  keywords?: readonly string[];
}

export const NAV_ITEMS = [
  {
    to: "/",
    label: "Assistant",
    icon: MessagesSquare,
    section: "workspace",
    keywords: ["home", "ask", "chat"],
  },
  {
    to: "/documents",
    label: "Document search",
    icon: FileSearch,
    section: "workspace",
    permission: "knowledge:read",
    keywords: ["policies", "procedures", "rag"],
  },
  {
    to: "/admin/usage",
    label: "Usage",
    icon: ChartColumn,
    section: "admin",
    permission: "audit:read",
    keywords: ["insights", "charts"],
  },
  {
    to: "/admin/audit",
    label: "Audit log",
    icon: ScrollText,
    section: "admin",
    permission: "audit:read",
    keywords: ["events", "security"],
  },
  {
    to: "/admin/feedback",
    label: "Feedback",
    icon: ThumbsUp,
    section: "admin",
    permission: "audit:read",
    keywords: ["ratings", "eval"],
  },
  {
    to: "/admin/health",
    label: "System health",
    icon: Activity,
    section: "admin",
    permission: "audit:read",
    keywords: ["status", "database", "ollama"],
  },
  {
    to: "/admin/data",
    label: "Data browser",
    icon: Database,
    section: "admin",
    permission: "data:read",
    keywords: ["tables", "erp"],
  },
  {
    to: "/account",
    label: "Account",
    icon: UserRound,
    section: "account",
    keywords: ["password", "profile", "sign out", "theme"],
  },
] as const satisfies readonly NavItem[];

export type NavPath = (typeof NAV_ITEMS)[number]["to"];

export function canOpen(user: Pick<UserProfile, "permissions">, item: NavItem): boolean {
  return !item.permission || can(user, item.permission);
}

/** The places this user may open, in order. */
export function navFor(user: Pick<UserProfile, "permissions">): NavItem[] {
  return NAV_ITEMS.filter((item) => canOpen(user, item));
}

export function navItem(to: NavPath): NavItem {
  const item = NAV_ITEMS.find((entry) => entry.to === to);
  if (!item) throw new Error(`No navigation item for ${to}`);
  return item;
}
