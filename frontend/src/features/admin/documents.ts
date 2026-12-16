/**
 * The Documents screen's data: what document search covers
 * (GET /admin/documents), uploads and removals.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { FOLDERS } from "@/features/documents/folders";
import { api, unwrap, type Schema } from "@/lib/api/client";

export type LibraryDocument = Schema<"LibraryDocument">;
export type DocumentLibrary = Schema<"DocumentLibrary">;
export type DocumentFolder = Schema<"DocumentFolder">;

export const documentKeys = { all: ["admin", "documents"] as const };

export function useDocumentLibrary() {
  return useQuery({
    queryKey: documentKeys.all,
    queryFn: () => unwrap(api.GET("/api/v1/admin/documents")),
  });
}

export interface UploadInput {
  file: File;
  folder: string;
  replace: boolean;
}

export function useUploadDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ file, folder, replace }: UploadInput) =>
      unwrap(
        api.POST("/api/v1/admin/documents", {
          // The typed body is only for the checker: the form below is sent.
          body: { file: file.name, folder, replace },
          bodySerializer: () => {
            const form = new FormData();
            form.append("file", file);
            form.append("folder", folder);
            form.append("replace", String(replace));
            return form;
          },
        }),
      ),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: documentKeys.all }),
  });
}

export function useRemoveDocument() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (sourcePath: string) =>
      unwrap(api.DELETE("/api/v1/admin/documents", { params: { query: { path: sourcePath } } })),
    onSuccess: (_, sourcePath) =>
      queryClient.setQueryData<DocumentLibrary>(documentKeys.all, (library) =>
        library
          ? {
              ...library,
              documents: library.documents.filter((d) => d.source_path !== sourcePath),
            }
          : library,
      ),
  });
}

/** "employee_handbook" -> "Employee handbook", known folders by name. */
export function folderLabel(folder: string): string {
  const known = FOLDERS.find((entry) => entry.id === folder);
  if (known) return known.label;
  const words = folder.replace(/[_-]+/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "Unfiled";
}

const READERS: Record<string, string> = {
  "knowledge:read": "Everyone who can search documents",
  "sales:read": "People with sales access",
  "finance:read": "People with finance access",
  "operations:read": "People with operations access",
  "inventory:read": "People with inventory access",
  "knowledge:restricted": "Administrators only",
};

/** Who may read a document, from the permission its folder requires. */
export function readersLabel(requiredPermission: string): string {
  return READERS[requiredPermission] ?? "Administrators only";
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** A reason the file can't be sent, checked before the upload starts.
 * The server checks the same things (and that the PDF opens). */
export function fileProblem(file: File, maxMb: number): string | null {
  if (!/\.pdf$/i.test(file.name)) return "Only PDF files can be uploaded.";
  if (file.size === 0) return "The file is empty.";
  if (file.size > maxMb * 1024 * 1024) return `The file is larger than ${maxMb} MB.`;
  return null;
}
