import { http, HttpResponse } from "msw";

import type { Schema } from "@/lib/api/client";

import { apiError } from "./fake-backend";
import { server } from "./server";

type LibraryDocument = Schema<"LibraryDocument">;

export const FOLDERS = [
  { folder: "company", access_level: "internal", required_permission: "knowledge:read" },
  { folder: "hr", access_level: "internal", required_permission: "knowledge:read" },
  { folder: "finance", access_level: "department", required_permission: "finance:read" },
];

export function libraryDocument(
  name: string,
  overrides: Partial<LibraryDocument> = {},
): LibraryDocument {
  return {
    source_path: `nexora_internal/hr/${name}`,
    document_name: name,
    folder: "hr",
    access_level: "internal",
    required_permission: "knowledge:read",
    pages: 4,
    chunks: 9,
    origin: "library",
    size_bytes: null,
    uploaded_by: null,
    uploaded_at: null,
    ...overrides,
  };
}

/** The documents API in memory: uploads and removals change the list,
 * and the same checks as the server answer with its errors. */
export function fakeDocuments({ documents = [] as LibraryDocument[], maxMb = 20 } = {}) {
  const state = documents.map((d) => structuredClone(d));
  const calls = { uploads: [] as { name: string; folder: string; replace: boolean }[] };

  server.use(
    http.get("*/api/v1/admin/documents", () =>
      HttpResponse.json({ documents: state, folders: FOLDERS, max_upload_mb: maxMb }),
    ),
    http.post("*/api/v1/admin/documents", async ({ request }) => {
      const form = await request.formData();
      const file = form.get("file") as File;
      const folder = String(form.get("folder"));
      const replace = form.get("replace") === "true";
      calls.uploads.push({ name: file.name, folder, replace });
      const text = await file.text();
      if (!text.startsWith("%PDF-"))
        return apiError(422, "validation_error", "This file isn’t a PDF.");
      const path = `uploads/${folder}/${file.name}`;
      const existing = state.findIndex((d) => d.source_path === path);
      if (existing >= 0 && !replace) {
        return apiError(409, "conflict", `${file.name} is already in ${folder}.`);
      }
      const rule = FOLDERS.find((f) => f.folder === folder)!;
      const document = libraryDocument(file.name, {
        source_path: path,
        folder,
        access_level: rule.access_level,
        required_permission: rule.required_permission,
        pages: 2,
        chunks: 3,
        origin: "upload",
        size_bytes: file.size,
        uploaded_by: "admin.user",
        uploaded_at: "2026-12-17T09:00:00Z",
      });
      if (existing >= 0) state.splice(existing, 1, document);
      else state.push(document);
      return HttpResponse.json(document, { status: 201 });
    }),
    http.delete("*/api/v1/admin/documents", ({ request }) => {
      const path = new URL(request.url).searchParams.get("path");
      const index = state.findIndex((d) => d.source_path === path);
      if (index < 0) return apiError(404, "not_found", "This document isn’t in the library.");
      state.splice(index, 1);
      return new HttpResponse(null, { status: 204 });
    }),
  );

  return { state, calls };
}
