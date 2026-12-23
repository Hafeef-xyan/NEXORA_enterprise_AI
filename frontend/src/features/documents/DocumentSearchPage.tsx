import {
  FileQuestion,
  FileText,
  RotateCcw,
  Search,
  SearchX,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { useId, useRef, useState, type ReactNode } from "react";

import type { ApiError } from "@/lib/api/errors";
import { useNow } from "@/lib/useNow";
import {
  Badge,
  Button,
  EmptyState,
  Notice,
  Page,
  PageHeader,
  SkeletonText,
  Spinner,
  type NoticeTone,
} from "@/ui";

import { Composer, type ComposerHandle } from "../assistant/Composer";
import { CopyAnswer } from "../assistant/CopyAnswer";
import { formatClock, formatDuration, listJoin, sourceNumbersLabel } from "../assistant/format";
import { Markdown } from "../assistant/Markdown";
import { folderAccess, folderLabel, searchExamples, useReadableFolders } from "./folders";
import {
  citesSources,
  groupSources,
  pagesLabel,
  type Grounding,
  type SearchResult,
} from "./result";
import { useDocumentSearch, type SearchState } from "./useDocumentSearch";

// backend app/api/schemas/rag.py RAGQueryRequest.query
const MAX_QUERY_LENGTH = 2000;

const plural = (count: number, one: string, many = `${one}s`) =>
  `${count.toLocaleString()} ${count === 1 ? one : many}`;

/** Ask the company documents directly, without the agents: one answer
 * from the folders this person may read, checked against its sources. */
export function DocumentSearchPage() {
  const folders = useReadableFolders();
  const { readable, withheld } = folderAccess(folders.data ?? []);
  const { state, search, stop, waitSeconds } = useDocumentSearch();
  const [draft, setDraft] = useState(() => (state.status === "idle" ? "" : state.query));
  const composerRef = useRef<ComposerHandle>(null);

  function pick(question: string) {
    setDraft(question);
    composerRef.current?.focus();
  }

  return (
    <Page title="Document search">
      <PageHeader
        eyebrow="Documents"
        title="Document search"
        description="Ask company policies and procedures directly, without the agents. Answers come only from the folders your role can read, and their figures and citations are checked against the passages they were written from."
      />

      <div className="mt-8">
        <Composer
          ref={composerRef}
          value={draft}
          onChange={setDraft}
          onSubmit={(query) => void search(query)}
          running={state.status === "searching"}
          onStop={stop}
          waitSeconds={waitSeconds}
          autoFocus
          label="Search company documents"
          placeholder="Ask about a policy or procedure…"
          action={{ label: "Search", icon: <Search aria-hidden="true" className="size-4" /> }}
          maxLength={MAX_QUERY_LENGTH}
        />
        <p className="mt-3 text-label text-ink-3">
          {folders.data ? (
            <>
              Searches {listJoin(readable.map((folder) => folder.label))}.
              {withheld.length > 0 &&
                ` ${listJoin(withheld.map((folder) => folder.label))} ${
                  withheld.length === 1 ? "isn’t" : "aren’t"
                } included in your role.`}
            </>
          ) : folders.isError ? (
            "Searches the folders your role can read."
          ) : (
            <>
              {/* Inline: this sits inside a paragraph. */}
              <span
                aria-hidden="true"
                className="inline-block h-3.5 w-72 max-w-full animate-pulse-soft rounded-sm bg-sunk align-middle"
              />
              <span className="sr-only">Checking which folders you can search…</span>
            </>
          )}
        </p>
      </div>

      <p role="status" className="sr-only">
        {announcement(state)}
      </p>

      <Outcome
        state={state}
        examples={searchExamples(folders.data ?? [])}
        onPick={pick}
        onRetry={(query) => void search(query)}
        waitSeconds={waitSeconds}
      />
    </Page>
  );
}

/** Said once as a search starts and settles, so screen-reader users
 * hear it without moving focus. A failed or stopped search is a
 * notice, which announces itself. */
function announcement(state: SearchState): string {
  switch (state.status) {
    case "searching":
      return "Searching your documents.";
    case "done":
      return state.result.retrievedCount === 0
        ? "No passages matched in your documents."
        : "Answer ready.";
    default:
      return "";
  }
}

function Outcome({
  state,
  examples,
  onPick,
  onRetry,
  waitSeconds,
}: {
  state: SearchState;
  examples: string[];
  onPick: (question: string) => void;
  onRetry: (query: string) => void;
  waitSeconds: number;
}) {
  switch (state.status) {
    case "idle":
      return <Examples examples={examples} onPick={onPick} />;
    case "searching":
      return <Searching startedAt={state.startedAt} />;
    case "stopped":
      return (
        <Notice
          className="mt-10"
          title="Search stopped"
          action={<SearchAgain onClick={() => onRetry(state.query)} />}
        >
          Nothing was searched. Edit the question or search again.
        </Notice>
      );
    case "failed": {
      const { title, tone, body } = failure(state.error, waitSeconds);
      return (
        <Notice
          className="mt-10"
          tone={tone}
          title={title}
          requestId={state.error.requestId}
          action={<SearchAgain onClick={() => onRetry(state.query)} disabled={waitSeconds > 0} />}
        >
          {body}
        </Notice>
      );
    }
    case "done":
      return <Answer result={state.result} durationMs={state.durationMs} />;
  }
}

function SearchAgain({ onClick, disabled }: { onClick: () => void; disabled?: boolean }) {
  return (
    <Button
      size="sm"
      onClick={onClick}
      disabled={disabled}
      icon={<RotateCcw aria-hidden="true" className="size-3.5" />}
    >
      Search again
    </Button>
  );
}

/** What went wrong, in words. The server's own message is used where it
 * is written for people; a 500's is not. */
function failure(
  error: ApiError,
  waitSeconds: number,
): { title: string; tone: NoticeTone; body: ReactNode } {
  switch (error.code) {
    case "rate_limited":
    case "busy":
      return {
        title: error.code === "busy" ? "NEXORA is busy" : "Please wait a moment",
        tone: "attention",
        body: (
          <>
            <p>{error.message}</p>
            <p className="mt-1 font-medium text-ink">
              {waitSeconds > 0 ? (
                <>
                  {/* The visible clock ticks; screen readers hear the wait once. */}
                  <span aria-hidden="true">
                    You can search again in{" "}
                    <span className="tabular-nums">{formatClock(waitSeconds * 1000)}</span>.
                  </span>
                  <span className="sr-only">
                    You can search again in{" "}
                    {plural(error.retryAfterSeconds ?? waitSeconds, "second")}.
                  </span>
                </>
              ) : (
                "You can search again now."
              )}
            </p>
          </>
        ),
      };
    case "timeout":
      return { title: "The search took too long", tone: "attention", body: error.message };
    case "service_unavailable":
    case "bad_gateway":
      return {
        title: "Document search isn’t available right now",
        tone: "trouble",
        body: error.message,
      };
    case "network_error":
      return { title: "Can’t reach NEXORA", tone: "trouble", body: error.message };
    case "forbidden":
      return { title: "Your role can’t search documents", tone: "trouble", body: error.message };
    case "validation_error":
      return {
        title: "This question can’t be searched",
        tone: "attention",
        body: error.fieldErrors.query ?? error.message,
      };
    default:
      return {
        title: "The search failed",
        tone: "trouble",
        body: "Something went wrong while searching. Please try again.",
      };
  }
}

function Examples({
  examples,
  onPick,
}: {
  examples: string[];
  onPick: (question: string) => void;
}) {
  const headingId = useId();
  if (examples.length === 0) return null;
  return (
    <section aria-labelledby={headingId} className="mt-12">
      <h2 id={headingId} className="text-title font-semibold text-ink">
        Try a question
      </h2>
      <p className="mt-1.5 text-ui text-ink-2">
        Each of these is answered by a document in your folders.
      </p>
      <ul className="mt-5 border-t border-rule">
        {examples.map((question) => (
          <li key={question} className="border-b border-rule py-3">
            <button
              type="button"
              onClick={() => onPick(question)}
              className="-mx-2 rounded-md px-2 py-1 text-left text-body text-ink-2 transition-colors hover:bg-sunk hover:text-ink"
            >
              “{question}”
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Searching({ startedAt }: { startedAt: number }) {
  const now = useNow(true);
  return (
    <section aria-busy="true" aria-label="Search in progress" className="mt-10">
      <p className="flex items-center gap-2 text-label text-ink-3">
        <Spinner className="size-3.5" />
        Reading the documents your role can see
        <span aria-hidden="true" className="tabular-nums">
          · {formatClock(now - startedAt)}
        </span>
      </p>
      <div className="mt-4 rounded-lg border border-rule bg-surface p-5">
        <SkeletonText lines={4} />
      </div>
    </section>
  );
}

function Answer({ result, durationMs }: { result: SearchResult; durationMs: number }) {
  const headingId = useId();
  const cited = citesSources(result);

  if (result.retrievedCount === 0) {
    return (
      <EmptyState
        className="mt-10 rounded-lg border border-rule bg-surface"
        icon={<SearchX aria-hidden="true" />}
        title="Nothing in your folders covers this"
        description="No passage in the documents your role can read matched the question. Try other words, or ask an administrator if the answer is in a folder you can’t search."
      />
    );
  }

  return (
    <article aria-labelledby={headingId} className="mt-10">
      <h2 id={headingId} className="text-title font-semibold break-words text-ink">
        {result.query}
      </h2>
      <p className="mt-1 text-label text-ink-3 tabular-nums">
        {plural(result.retrievedCount, "passage")} · {formatDuration(durationMs)}
      </p>

      <div className="mt-4 overflow-hidden rounded-lg border border-rule bg-surface">
        <Verdict grounding={result.grounding} cited={cited} />
        <Markdown className="px-5 py-4">{result.answer}</Markdown>
        <div className="flex justify-end border-t border-rule px-3 py-2">
          <CopyAnswer text={result.answer} />
        </div>
      </div>

      <Sources result={result} cited={cited} />
    </article>
  );
}

/** The automatic check, as a verdict above the answer. It covers
 * figures and citations, so it never claims more than that: an answer
 * that cites nothing gets no "checked" mark. */
function Verdict({ grounding, cited }: { grounding: Grounding; cited: boolean }) {
  if (grounding.grounded && !cited) {
    return (
      <div className="flex items-start gap-3 border-b border-rule bg-sunk px-5 py-3">
        <FileQuestion aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-ink-3" />
        <div>
          <p className="text-ui font-medium text-ink">No source cited</p>
          <p className="text-label text-ink-2">
            This answer doesn’t point to any of the passages the search found.
          </p>
        </div>
      </div>
    );
  }

  if (grounding.grounded) {
    return (
      <div className="flex items-start gap-3 border-b border-rule bg-good-soft px-5 py-3">
        <ShieldCheck aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-good" />
        <div>
          <p className="text-ui font-medium text-ink">Checked against the sources</p>
          <p className="text-label text-ink-2">
            Every figure and citation in this answer appears in the passages it was written from.
          </p>
        </div>
      </div>
    );
  }

  const { unsupportedNumbers: numbers, unknownCitations: citations } = grounding;
  return (
    <div className="flex items-start gap-3 border-b border-rule bg-attention-soft px-5 py-3">
      <ShieldAlert aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-attention" />
      <div>
        <p className="text-ui font-medium text-ink">
          Some of this answer isn’t backed by the sources
        </p>
        {numbers.length > 0 || citations.length > 0 ? (
          <ul className="mt-1 flex flex-col gap-0.5 text-label text-ink-2">
            {numbers.length > 0 && (
              <li>
                {numbers.length === 1 ? "A figure" : "Figures"} not found in the passages:{" "}
                <span className="font-medium text-ink tabular-nums">{numbers.join(", ")}</span>
              </li>
            )}
            {citations.length > 0 && (
              <li>
                Cites {citations.length === 1 ? "a passage" : "passages"} it wasn’t given:{" "}
                <span className="font-medium text-ink">
                  {citations.map((number) => `Source ${number}`).join(", ")}
                </span>
              </li>
            )}
          </ul>
        ) : (
          <p className="text-label text-ink-2">The answer couldn’t be checked.</p>
        )}
        <p className="mt-1 text-label text-ink-2">
          Check it against the documents below before you rely on it.
        </p>
      </div>
    </div>
  );
}

/** The documents behind the answer; when it cites none, the closest
 * matches the search found, said as such. */
function Sources({ result, cited }: { result: SearchResult; cited: boolean }) {
  const headingId = useId();
  const documents = groupSources(result.sources);
  if (documents.length === 0) return null;
  return (
    <section aria-labelledby={headingId} className="mt-8">
      <div className="flex items-baseline justify-between gap-4">
        <h3 id={headingId} className="text-ui font-semibold text-ink">
          {cited ? "Sources" : "Closest matches"}
        </h3>
        <p className="text-label text-ink-3">{plural(documents.length, "document")}</p>
      </div>
      {!cited && (
        <p className="mt-1 text-label text-ink-3">
          Found by the search, but the answer doesn’t use them.
        </p>
      )}
      <ul className="mt-3 border-t border-rule">
        {documents.map((document) => (
          <li key={document.key} className="flex items-start gap-3 border-b border-rule py-3">
            <FileText aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-ink-3" />
            <div className="min-w-0 flex-1">
              <p className="text-ui font-medium break-words text-ink">{document.title}</p>
              {(document.pages.length > 0 || document.passages.length > 0) && (
                <p className="text-label text-ink-3 tabular-nums">
                  {[pagesLabel(document.pages), sourceNumbersLabel(document.passages)]
                    .filter(Boolean)
                    .join(" · ")}
                </p>
              )}
            </div>
            {document.category && <Badge>{folderLabel(document.category)}</Badge>}
          </li>
        ))}
      </ul>
    </section>
  );
}
