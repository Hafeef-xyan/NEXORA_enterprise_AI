import type { Schema } from "@/lib/api/client";

import { documentTitle } from "../assistant/format";
import type { DocumentSource } from "../assistant/stream";

/**
 * The automatic check of an answer against the passages it was written
 * from (backend app/guardrails/grounding.py): every "Source N" it cites
 * was given to the model, and every number in it appears in those
 * passages or in the question. It checks figures and citations, not
 * wording.
 */
export interface Grounding {
  grounded: boolean;
  /** "Source N" citations with no such source. */
  unknownCitations: number[];
  /** Numbers found in neither the passages nor the question. */
  unsupportedNumbers: string[];
}

export interface SearchResult {
  query: string;
  answer: string;
  /** Passages found among the documents this person may read. */
  retrievedCount: number;
  grounding: Grounding;
  /** One entry per document page, in ranking order. */
  sources: DocumentSource[];
}

/** One document behind an answer, with the pages it was found on. */
export interface SourceDocument {
  key: string;
  title: string;
  category: string | null;
  pages: number[];
}

type RawResult = Schema<"RAGQueryResponse">;

const text = (value: unknown): string | null => (typeof value === "string" ? value : null);

/**
 * The API types grounding and sources loosely (as dictionaries), so
 * read them field by field: a missing or odd field never breaks the
 * screen, and an unreadable verdict is never shown as "backed".
 */
export function toSearchResult(raw: RawResult): SearchResult {
  const grounding = raw.grounding;
  return {
    query: raw.query,
    answer: raw.answer,
    retrievedCount: raw.retrieved_count,
    grounding: {
      grounded: grounding.grounded === true,
      unknownCitations: Array.isArray(grounding.unknown_citations)
        ? grounding.unknown_citations.filter((entry): entry is number => typeof entry === "number")
        : [],
      unsupportedNumbers: Array.isArray(grounding.unsupported_numbers)
        ? grounding.unsupported_numbers.map(String)
        : [],
    },
    sources: raw.sources.map((source) => ({
      document_name: text(source.document_name),
      source_path: text(source.source_path),
      page_number: typeof source.page_number === "number" ? source.page_number : null,
      category: text(source.category),
    })),
  };
}

/** Pages of the same document together, documents in the order the
 * search ranked them, pages in reading order. */
export function groupSources(sources: readonly DocumentSource[]): SourceDocument[] {
  const groups = new Map<string, SourceDocument>();
  for (const source of sources) {
    const key = source.source_path ?? source.document_name ?? "unknown";
    let group = groups.get(key);
    if (!group) {
      group = { key, title: documentTitle(source), category: source.category, pages: [] };
      groups.set(key, group);
    }
    if (source.page_number !== null && !group.pages.includes(source.page_number)) {
      group.pages.push(source.page_number);
    }
  }
  for (const group of groups.values()) group.pages.sort((a, b) => a - b);
  return [...groups.values()];
}

/** "Page 4", "Pages 2 and 5", "Pages 1, 3 and 8". */
export function pagesLabel(pages: readonly number[]): string {
  if (pages.length === 0) return "";
  if (pages.length === 1) return `Page ${pages[0]}`;
  return `Pages ${pages.slice(0, -1).join(", ")} and ${pages.at(-1)}`;
}

// As backend app/guardrails/grounding.py CITATION.
const CITATION = /\bSource\s*\d+/i;

/**
 * Whether the answer points to what it was written from: a "Source N"
 * citation, or a source document by name (the answer prompt asks for
 * one of the two on every point). An answer that names neither, such
 * as "this isn't in your documents", did not use the passages found,
 * so its passing check says nothing about them.
 */
export function citesSources(result: Pick<SearchResult, "answer" | "sources">): boolean {
  if (CITATION.test(result.answer)) return true;
  const text = result.answer.replace(/[_-]+/g, " ").toLowerCase();
  return groupSources(result.sources).some((document) =>
    text.includes(document.title.toLowerCase()),
  );
}
