/**
 * Every place in the app, once. The rail, the command menu and the
 * route guards all read this list, so a screen is offered exactly when
 * its route would let the user in.
 */
import {
  Activity,
  Bell,
  ChartColumn,
  ChartNoAxesCombined,
  Database,
  FileSearch,
  FileStack,
  IdCard,
  MessagesSquare,
  ReceiptText,
  Newspaper,
  ScrollText,
  ThumbsUp,
  UserRound,
  UsersRound,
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
  /** Any one of these opens the screen; it shows what each allows. */
  anyPermission?: readonly Permission[];
  /** The screen mixes every branch's data, so it also needs access to
   * all branches (the server refuses it otherwise). */
  allBranches?: true;
  /** Extra words the command menu matches on. */
  keywords?: readonly string[];
}

const DATA_AREAS = [
  "sales:read",
  "finance:read",
  "operations:read",
  "inventory:read",
  "hr:read",
] as const satisfies readonly Permission[];

export const NAV_ITEMS = [
  {
    to: "/",
    label: "Assistant",
    icon: MessagesSquare,
    section: "workspace",
    keywords: ["home", "ask", "chat"],
  },
  {
    to: "/briefing",
    label: "Daily briefing",
    icon: Newspaper,
    section: "workspace",
    anyPermission: DATA_AREAS,
    keywords: ["today", "morning", "summary", "figures"],
  },
  {
    to: "/alerts",
    label: "Alerts",
    icon: Bell,
    section: "workspace",
    // No rule watches HR records: people are not alerts.
    anyPermission: ["sales:read", "finance:read", "operations:read", "inventory:read"],
    keywords: ["watch", "low stock", "overdue", "notifications"],
  },
  {
    to: "/insights",
    label: "Insights",
    icon: ChartNoAxesCombined,
    section: "workspace",
    anyPermission: DATA_AREAS,
    keywords: ["dashboard", "kpi", "revenue", "figures", "report"],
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
    to: "/sales",
    label: "Sales",
    icon: ReceiptText,
    section: "workspace",
    anyPermission: ["sales:record", "sales:refund"],
    keywords: ["sale", "sell", "order", "invoice", "record", "refund", "cancel"],
  },
  {
    to: "/employees",
    label: "Employees",
    icon: IdCard,
    section: "workspace",
    permission: "employees:manage",
    keywords: ["hr", "hire", "staff", "salary", "leaving"],
  },
  {
    to: "/admin/usage",
    label: "Usage",
    icon: ChartColumn,
    section: "admin",
    permission: "audit:read",
    allBranches: true,
    keywords: ["insights", "charts"],
  },
  {
    to: "/admin/users",
    label: "Users",
    icon: UsersRound,
    section: "admin",
    permission: "users:manage",
    allBranches: true,
    keywords: ["people", "invite", "accounts", "access", "branches", "password"],
  },
  {
    to: "/admin/documents",
    label: "Documents",
    icon: FileStack,
    section: "admin",
    permission: "documents:manage",
    keywords: ["upload", "pdf", "policies", "knowledge base", "library"],
  },
  {
    to: "/admin/audit",
    label: "Audit log",
    icon: ScrollText,
    section: "admin",
    permission: "audit:read",
    allBranches: true,
    keywords: ["events", "security"],
  },
  {
    to: "/admin/feedback",
    label: "Feedback",
    icon: ThumbsUp,
    section: "admin",
    permission: "audit:read",
    allBranches: true,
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
    allBranches: true,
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

type NavUser = Pick<UserProfile, "permissions" | "access">;

export function canOpen(user: NavUser, item: NavItem): boolean {
  if (item.permission && !can(user, item.permission)) return false;
  if (item.anyPermission && !item.anyPermission.some((permission) => can(user, permission))) {
    return false;
  }
  return !item.allBranches || user.access.all_branches;
}

/** The places this user may open, in order. */
export function navFor(user: NavUser): NavItem[] {
  return NAV_ITEMS.filter((item) => canOpen(user, item));
}

export function navItem(to: NavPath): NavItem {
  const item = NAV_ITEMS.find((entry) => entry.to === to);
  if (!item) throw new Error(`No navigation item for ${to}`);
  return item;
}
