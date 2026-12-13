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

/** One document behind an answer, with the pages it was found on and
 * the "Source N" numbers the answer can cite it by. */
export interface SourceDocument {
  key: string;
  title: string;
  category: string | null;
  pages: number[];
  passages: number[];
}

/** The API's result, in the screen's words. */
export function toSearchResult(raw: Schema<"RAGQueryResponse">): SearchResult {
  return {
    query: raw.query,
    answer: raw.answer,
    retrievedCount: raw.retrieved_count,
    grounding: {
      grounded: raw.grounding.grounded,
      unknownCitations: raw.grounding.unknown_citations,
      unsupportedNumbers: raw.grounding.unsupported_numbers,
    },
    sources: raw.sources,
  };
}

/** Pages of the same document together, documents in the order the
 * search ranked them, pages and source numbers in order. */
export function groupSources(sources: readonly DocumentSource[]): SourceDocument[] {
  const groups = new Map<string, SourceDocument>();
  for (const source of sources) {
    const key = source.source_path ?? source.document_name ?? "unknown";
    let group = groups.get(key);
    if (!group) {
      group = {
        key,
        title: documentTitle(source),
        category: source.category,
        pages: [],
        passages: [],
      };
      groups.set(key, group);
    }
    if (source.page_number !== null && !group.pages.includes(source.page_number)) {
      group.pages.push(source.page_number);
    }
    for (const number of source.passages) {
      if (!group.passages.includes(number)) group.passages.push(number);
    }
  }
  for (const group of groups.values()) {
    group.pages.sort((a, b) => a - b);
    group.passages.sort((a, b) => a - b);
  }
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
