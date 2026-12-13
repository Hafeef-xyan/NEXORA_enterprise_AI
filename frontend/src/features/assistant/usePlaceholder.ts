import { useUser } from "@/features/auth/useSession";

import { agentAccess } from "./capabilities";
import { listJoin } from "./format";

/** The API's limit for one message (ChatRequest.message). */
export const MAX_QUESTION_LENGTH = 4000;

/** "Ask about sales, inventory or company documents…", from the role. */
export function usePlaceholder(): string {
  const { allowed } = agentAccess(useUser());
  const topics = allowed.map((agent) =>
    agent.id === "knowledge" ? "company documents" : agent.label.toLowerCase(),
  );
  if (topics.length === 0) return "Ask a question…";
  const joined = listJoin(topics).replace(/ and ([^,]+)$/, " or $1");
  return `Ask about ${joined}…`;
}
