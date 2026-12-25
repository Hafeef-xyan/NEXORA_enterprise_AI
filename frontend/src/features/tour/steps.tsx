import type { ReactNode } from "react";

import { navFor } from "@/app/navigation";
import { agentAccess, CAPABILITIES } from "@/features/assistant/capabilities";
import type { UserProfile } from "@/features/auth/session";
import type { AgentId } from "@/lib/agents";
import { cx } from "@/lib/cx";
import type { DottieMood } from "@/ui/dottie";

export interface TourStep {
  title: string;
  mood: DottieMood;
  agents?: readonly AgentId[];
  body: ReactNode;
}

/** What a screen is for, in the tour. Screens not listed here (the
 * assistant, the account) are covered by other steps. */
const SCREENS: Record<string, string> = {
  "/briefing": "the month so far, in under a minute",
  "/alerts": "what may need attention, such as low stock",
  "/insights": "charts for each area you cover",
  "/documents": "search the company’s policies directly",
  "/admin/usage": "how much NEXORA is used",
  "/admin/users": "invite people and set what they can see",
  "/admin/documents": "what document search covers",
  "/admin/audit": "who did what, and when",
  "/admin/feedback": "how people rated the answers",
  "/admin/health": "whether every part is running",
  "/admin/data": "the ERP tables behind the answers",
};

/** The tour for one person: only what their role can use. */
export function tourSteps(user: UserProfile): TourStep[] {
  const { allowed } = agentAccess(user);
  const example = allowed[0] && CAPABILITIES[allowed[0].id].examples[0];
  const screens = navFor(user).filter((item) => item.to in SCREENS);

  const steps: (TourStep | false)[] = [
    {
      title: "Welcome to NEXORA",
      mood: "hello",
      body: (
        <p>
          Ask about company records in plain words, and get an answer that shows where it came from.
          Here is a quick look around. It takes about a minute.
        </p>
      ),
    },
    allowed.length > 0 && {
      title: "What you can ask about",
      mood: "working",
      agents: allowed.map((agent) => agent.id),
      body: (
        <>
          <p>Your role covers:</p>
          <ul className="mt-2 flex flex-col gap-1.5">
            {allowed.map((agent) => (
              <li key={agent.id} className="flex items-baseline gap-2">
                <span
                  aria-hidden="true"
                  className={cx("size-2 shrink-0 rounded-full", agent.dotClass)}
                />
                <span>
                  <span className="font-medium text-ink">{agent.label}:</span>{" "}
                  {CAPABILITIES[agent.id].scope}
                </span>
              </li>
            ))}
          </ul>
          <p className="mt-3">For example: “{example}”</p>
        </>
      ),
    },
    allowed.length > 0 && {
      title: "How an answer is made",
      mood: "writing",
      body: (
        <p>
          NEXORA sends your question to the right agents and shows which ones are working. The
          answer comes with its sources, so check them before you rely on a figure. You can stop it
          at any time.
        </p>
      ),
    },
    screens.length > 0 && {
      title: "Your other screens",
      mood: "curious",
      body: (
        <ul className="flex flex-col gap-1.5">
          {screens.map((item) => (
            <li key={item.to}>
              <span className="font-medium text-ink">{item.label}:</span> {SCREENS[item.to]}
            </li>
          ))}
        </ul>
      ),
    },
    {
      title: "Make it yours",
      mood: "delighted",
      body: (
        <p>
          On your Account page you can change the colours, have answers read aloud, and choose how
          much you see of Dottie, NEXORA’s character. This tour is there too, if you want it again.
        </p>
      ),
    },
  ];
  return steps.filter((step) => step !== false);
}
