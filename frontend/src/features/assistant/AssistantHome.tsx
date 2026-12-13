import { KeyRound } from "lucide-react";
import { useId } from "react";

import { roleSummary } from "@/features/auth/permissions";
import { useUser } from "@/features/auth/useSession";
import { findAgent } from "@/lib/agents";
import { cx } from "@/lib/cx";
import { EmptyState, Page, PageHeader } from "@/ui";

import { agentAccess, CAPABILITIES } from "./capabilities";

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

/** The start of every conversation: what this person's role can ask,
 * with questions known to work. The composer arrives in F2. */
export function AssistantHome() {
  const user = useUser();
  const askId = useId();
  const combinedId = useId();
  const { allowed, withheld, combined } = agentAccess(user);
  const role = roleSummary(user);

  return (
    <Page title="Assistant">
      <PageHeader
        eyebrow={role}
        title={`${greeting(new Date().getHours())}, ${firstName(user.username)}`}
        description="Ask a question in plain words. NEXORA sends it to the right agents and shows which ones answered and where each figure came from."
      />

      {allowed.length === 0 ? (
        <EmptyState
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
                  <ul className="flex flex-col gap-2">
                    {capability.examples.map((question) => (
                      <li key={question} className="text-body text-ink-2">
                        “{question}”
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
                <p className="text-body text-ink-2">“{entry.question}”</p>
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
  );
}
