/**
 * The knowledge base's folders, as people call them, with example
 * questions the sample documents in each folder answer.
 *
 * Who may search which folder comes from the API (GET /rag/folders),
 * from the same rules the server filters every search with; nothing
 * here decides access.
 */
import { useQuery } from "@tanstack/react-query";

import { api, unwrap, type Schema } from "@/lib/api/client";

export type ReadableFolder = Schema<"DocumentFolder">;

interface Folder {
  id: string;
  label: string;
  examples: readonly string[];
}

export const FOLDERS: readonly Folder[] = [
  {
    id: "company",
    label: "Company",
    examples: [
      "How many remote-working days can employees request per week?",
      "Within how many working days must expense claims be submitted?",
    ],
  },
  {
    id: "employee_handbook",
    label: "Employee handbook",
    examples: [],
  },
  {
    id: "hr",
    label: "HR",
    examples: ["How many days of annual leave do employees get?"],
  },
  {
    id: "it",
    label: "IT",
    examples: ["What should employees avoid when choosing a password?"],
  },
  {
    id: "finance",
    label: "Finance",
    examples: ["How are supplier invoices approved for payment?"],
  },
  {
    id: "sales",
    label: "Sales",
    examples: ["What is the procedure for customer refunds?"],
  },
  {
    id: "inventory",
    label: "Inventory",
    examples: ["What should staff do when goods arrive damaged?"],
  },
  {
    id: "procurement",
    label: "Procurement",
    examples: ["How are new vendors onboarded?"],
  },
];

/** The folders this person's searches cover, as the server says. */
export function useReadableFolders() {
  return useQuery({
    queryKey: ["documents", "folders"],
    queryFn: () => unwrap(api.GET("/api/v1/rag/folders")),
    staleTime: 5 * 60_000,
  });
}

/** The folders a search covers, and the known ones the person's role
 * leaves out, in the fixed folder order. */
export function folderAccess(folders: readonly ReadableFolder[]) {
  const readableIds = new Set(folders.map((folder) => folder.folder));
  const order = (id: string) => {
    const index = FOLDERS.findIndex((folder) => folder.id === id);
    return index === -1 ? FOLDERS.length : index;
  };
  return {
    readable: [...folders]
      .sort((a, b) => order(a.folder) - order(b.folder))
      .map((folder) => ({
        id: folder.folder,
        label: folderLabel(folder.folder),
        department: folder.access_level === "department",
      })),
    withheld: FOLDERS.filter((folder) => !readableIds.has(folder.id)).map(({ id, label }) => ({
      id,
      label,
    })),
  };
}

const MAX_EXAMPLES = 4;
const MAX_DEPARTMENT_EXAMPLES = 2;

const examplesOf = (id: string) => FOLDERS.find((folder) => folder.id === id)?.examples ?? [];

/** Up to four questions this person can search: their own
 * departments' procedures first, then company-wide policies. */
export function searchExamples(folders: readonly ReadableFolder[]): string[] {
  const { readable } = folderAccess(folders);
  const department = readable
    .filter((folder) => folder.department)
    .flatMap((folder) => examplesOf(folder.id))
    .slice(0, MAX_DEPARTMENT_EXAMPLES);
  const companyWide = readable
    .filter((folder) => !folder.department)
    .flatMap((folder) => examplesOf(folder.id));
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
