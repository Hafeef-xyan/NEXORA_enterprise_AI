import { useUser } from "@/features/auth/useSession";
import type { AgentId } from "@/lib/agents";

import { agentAccess } from "./capabilities";
import { listJoin } from "./format";

/** The API's limit for one message (ChatRequest.message). */
export const MAX_QUESTION_LENGTH = 4000;

/** How each agent's subject reads mid-sentence. */
const TOPIC: Partial<Record<AgentId, string>> = {
  hr: "people",
  knowledge: "company documents",
};

/** "Ask about sales, inventory or company documents…", from the role. */
export function usePlaceholder(): string {
  const { allowed } = agentAccess(useUser());
  const topics = allowed.map((agent) => TOPIC[agent.id] ?? agent.label.toLowerCase());
  if (topics.length === 0) return "Ask a question…";
  const joined = listJoin(topics).replace(/ and ([^,]+)$/, " or $1");
  return `Ask about ${joined}…`;
}
