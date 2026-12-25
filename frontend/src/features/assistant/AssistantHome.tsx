import { KeyRound } from "lucide-react";
import { lazy, Suspense, useId, useRef, useState } from "react";

import { roleSummary } from "@/features/auth/permissions";
import { useUser } from "@/features/auth/useSession";
import { BriefingInvite } from "@/features/briefing/BriefingInvite";
import {
  DottieBeside,
  DottieEmptyState,
  DottieGreeter,
  DottieGreeting,
} from "@/features/dottie/DottieSpots";
import { WelcomeTour } from "@/features/tour/WelcomeTour";
import { useListening } from "@/features/voice/listening";
import { canOpen, navItem } from "@/app/navigation";
import { findAgent } from "@/lib/agents";
import { cx } from "@/lib/cx";
import { Notice, Page, PageHeader } from "@/ui";

import { agentAccess, CAPABILITIES } from "./capabilities";
import { ScopeNote } from "./ScopeNote";
import { Composer, type ComposerHandle } from "./Composer";
import { chatStore } from "./chat-store";
import { ComposerNotice } from "./ComposerNotice";
import { moodFor, runningAgents } from "./dottie-mood";
import { useLiveTurns } from "./queries";
import { isSettled } from "./turn";
import { useAskFlow } from "./useAskFlow";

const AlertsInvite = lazy(() => import("@/features/alerts/AlertsInvite"));

/** "nikhil.nair.7" -> "Nikhil": usernames are first.last.n in the ERP. */
function firstName(username: string): string {
  const first = username.split(/[._@-]/)[0] || username;
  return first.charAt(0).toUpperCase() + first.slice(1);
}

function greeting(hour: number): string {
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

function listJoin(items: string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
}

/** An example question: picking one puts it in the composer to edit or send. */
function Example({ question, onPick }: { question: string; onPick: (question: string) => void }) {
  return (
    <button
      type="button"
      onClick={() => onPick(question)}
      className="-mx-2 rounded-md px-2 py-1 text-left text-body text-ink-2 transition-colors hover:bg-sunk hover:text-ink"
    >
      “{question}”
    </button>
  );
}

/** The start of every conversation: what this person's role can ask,
 * with questions known to work, and the composer. Asking opens the new
 * conversation at its own address as soon as the server names it. */
export function AssistantHome() {
  const user = useUser();
  const askId = useId();
  const combinedId = useId();
  const { allowed, withheld, combined } = agentAccess(user);
  const role = roleSummary(user);
  const { draft, setDraft, send, notice, dismiss, waitSeconds } = useAskFlow(null);
  const live = useLiveTurns();
  const [askedId, setAskedId] = useState<string | null>(null);
  const composerRef = useRef<ComposerHandle | null>(null);
  // The question just asked here, until its conversation opens. A
  // refusal before the stream opens comes back as `notice`; this is
  // the rarer stream that ended before naming a conversation.
  const asked = live.find((turn) => turn.id === askedId);
  const sending = asked !== undefined && !isSettled(asked) && !asked.conversationId;
  const failed = asked?.phase === "failed" ? asked.error : null;

  const [news, setNews] = useState(false);
  const hearing = useListening();
  const mood = moodFor({ turn: asked, draft, notice, waitSeconds, hearing });

  function pick(question: string) {
    setDraft(question);
    composerRef.current?.focus();
  }

  function submit(question: string) {
    setAskedId(send(question));
  }

  return (
    <div className="flex min-h-[calc(100dvh-3.5rem)] flex-col lg:min-h-dvh">
      <Page title="Assistant" className="flex-1">
        <div className="flex items-end justify-between gap-4">
          <div className="min-w-0 flex-1">
            <PageHeader
              eyebrow={role}
              title={`${greeting(new Date().getHours())}, ${firstName(user.username)}`}
              description="Ask a question in plain words. NEXORA sends it to the right agents and shows which ones answered and where each figure came from."
            />
            {allowed.length > 0 && <DottieGreeting hidden={mood !== "hello"} />}
          </div>
          {allowed.length > 0 && (
            <DottieGreeter mood={news && mood === "hello" ? "noticed" : mood} />
          )}
        </div>
        <WelcomeTour />
        {canOpen(user, navItem("/alerts")) && (
          <Suspense fallback={null}>
            <AlertsInvite onNews={setNews} />
          </Suspense>
        )}
        {canOpen(user, navItem("/briefing")) && <BriefingInvite />}

        {allowed.length === 0 ? (
          <DottieEmptyState
            mood="curious"
            className="mt-10 rounded-lg border border-rule bg-surface"
            icon={<KeyRound aria-hidden="true" />}
            title="Your role can’t ask about any data yet"
            description="Ask an administrator to give your account a role, such as Sales or Finance."
          />
        ) : (
          <section aria-labelledby={askId} className="mt-12">
            <h2 id={askId} className="text-title font-semibold text-ink">
              What you can ask
            </h2>
            <p className="mt-1.5 text-ui text-ink-2">
              Examples for each agent your role can use. The sample company data covers 2017.
            </p>
            <ul className="mt-5 border-t border-rule">
              {allowed.map((agent) => {
                const capability = CAPABILITIES[agent.id];
                return (
                  <li
                    key={agent.id}
                    className="grid gap-x-10 gap-y-3 border-b border-rule py-5 md:grid-cols-[13rem_1fr]"
                  >
                    <div>
                      <h3 className="flex items-center gap-2 font-sans text-ui font-semibold text-ink">
                        <span
                          aria-hidden="true"
                          className={cx("size-2 rounded-full", agent.dotClass)}
                        />
                        {agent.label}
                      </h3>
                      <p className="mt-1 text-label text-ink-3">{capability.scope}</p>
                    </div>
                    <ul className="flex flex-col gap-1">
                      {capability.examples.map((question) => (
                        <li key={question}>
                          <Example question={question} onPick={pick} />
                        </li>
                      ))}
                    </ul>
                  </li>
                );
              })}
            </ul>
          </section>
        )}

        {combined.length > 0 && (
          <section aria-labelledby={combinedId} className="mt-12">
            <h2 id={combinedId} className="text-title font-semibold text-ink">
              Questions for more than one agent
            </h2>
            <p className="mt-1.5 text-ui text-ink-2">
              NEXORA plans the work, runs the agents side by side or one after another, and combines
              what they find into one answer.
            </p>
            <ul className="mt-5 border-t border-rule">
              {combined.map((entry) => (
                <li
                  key={entry.question}
                  className="flex flex-col gap-2 border-b border-rule py-4 md:flex-row md:items-baseline md:justify-between md:gap-10"
                >
                  <Example question={entry.question} onPick={pick} />
                  <p className="flex shrink-0 items-center gap-3 text-label text-ink-3">
                    {entry.agents.map((id) => {
                      const agent = findAgent(id);
                      return agent ? (
                        <span key={id} className="inline-flex items-center gap-1.5">
                          <span
                            aria-hidden="true"
                            className={cx("size-2 rounded-full", agent.dotClass)}
                          />
                          {agent.label}
                        </span>
                      ) : null;
                    })}
                  </p>
                </li>
              ))}
            </ul>
          </section>
        )}

        {withheld.length > 0 && allowed.length > 0 && (
          <p className="mt-10 text-label text-ink-3">
            Not included in your role: {listJoin(withheld.map((agent) => agent.label))}. If you need
            them for your work, ask an administrator.
          </p>
        )}
      </Page>

      {allowed.length > 0 && (
        <div className="sticky bottom-0 border-t border-rule bg-bg/95 backdrop-blur-sm">
          <div className="mx-auto flex w-full max-w-3xl flex-col gap-3 px-5 py-3 sm:px-8 lg:px-10">
            {notice ? (
              <ComposerNotice error={notice} waitSeconds={waitSeconds} onDismiss={dismiss} />
            ) : (
              failed && (
                <Notice
                  tone="trouble"
                  title="Your question wasn’t answered"
                  requestId={failed.requestId}
                >
                  {failed.message}
                </Notice>
              )
            )}
            <DottieBeside mood={mood} agents={runningAgents(asked)} quietOnly>
              <Composer
                value={draft}
                onChange={setDraft}
                onSubmit={submit}
                running={sending}
                onStop={() => asked && chatStore.stop(asked.id)}
                waitSeconds={waitSeconds}
                ref={composerRef}
                autoFocus
              />
            </DottieBeside>
            <ScopeNote />
          </div>
        </div>
      )}
    </div>
  );
}
