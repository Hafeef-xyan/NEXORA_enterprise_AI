/**
 * The knowledge base's folders and who may search them, as the backend
 * decides it (backend/app/rag/access.py CATEGORY_ACCESS): company-wide
 * folders need knowledge:read, a department's procedures need that
 * department's data permission. The server filters every search by
 * these rules; this copy only tells people what their search covers.
 *
 * Documents outside these folders are restricted to administrators
 * (knowledge:restricted). There are none today, so they are not listed.
 *
 * The example questions are answered by the sample documents in each
 * folder.
 */
import { can, type Permission } from "@/features/auth/permissions";
import type { UserProfile } from "@/features/auth/session";

interface Folder {
  id: string;
  label: string;
  permission: Permission;
  examples: readonly string[];
}

export const FOLDERS: readonly Folder[] = [
  {
    id: "company",
    label: "Company",
    permission: "knowledge:read",
    examples: [
      "How many remote-working days can employees request per week?",
      "Within how many working days must expense claims be submitted?",
    ],
  },
  {
    id: "employee_handbook",
    label: "Employee handbook",
    permission: "knowledge:read",
    examples: [],
  },
  {
    id: "hr",
    label: "HR",
    permission: "knowledge:read",
    examples: ["How many days of annual leave do employees get?"],
  },
  {
    id: "it",
    label: "IT",
    permission: "knowledge:read",
    examples: ["What should employees avoid when choosing a password?"],
  },
  {
    id: "finance",
    label: "Finance",
    permission: "finance:read",
    examples: ["How are supplier invoices approved for payment?"],
  },
  {
    id: "sales",
    label: "Sales",
    permission: "sales:read",
    examples: ["What is the procedure for customer refunds?"],
  },
  {
    id: "inventory",
    label: "Inventory",
    permission: "inventory:read",
    examples: ["What should staff do when goods arrive damaged?"],
  },
  {
    id: "procurement",
    label: "Procurement",
    permission: "operations:read",
    examples: ["How are new vendors onboarded?"],
  },
];

/** The folders this person's searches cover, and the ones their role
 * leaves out, in the fixed folder order. */
export function folderAccess(user: Pick<UserProfile, "permissions">) {
  return {
    readable: FOLDERS.filter((folder) => can(user, folder.permission)),
    withheld: FOLDERS.filter((folder) => !can(user, folder.permission)),
  };
}

const MAX_EXAMPLES = 4;
const MAX_DEPARTMENT_EXAMPLES = 2;

/** Up to four questions this person can search: their own
 * departments' procedures first, then company-wide policies. */
export function searchExamples(user: Pick<UserProfile, "permissions">): string[] {
  const { readable } = folderAccess(user);
  const department = readable
    .filter((folder) => folder.permission !== "knowledge:read")
    .flatMap((folder) => folder.examples)
    .slice(0, MAX_DEPARTMENT_EXAMPLES);
  const companyWide = readable
    .filter((folder) => folder.permission === "knowledge:read")
    .flatMap((folder) => folder.examples);
  return [...department, ...companyWide].slice(0, MAX_EXAMPLES);
}

/** "employee_handbook" -> "Employee handbook"; a folder added later
 * still reads well. */
export function folderLabel(category: string): string {
  const known = FOLDERS.find((folder) => folder.id === category.toLowerCase());
  if (known) return known.label;
  const words = category.replace(/[_-]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}
