import { useCallback, useState } from "react";

import type { ApiError } from "@/lib/api/errors";

import { useAsk, useAskWait } from "./queries";

interface Rejection {
  error: ApiError;
  /** Sent again from an earlier question ("Ask again"), not typed. */
  retry: boolean;
}

/**
 * The composer's side of asking, shared by the home and conversation
 * screens: the draft, sending it, and what to show when the server
 * refuses a question before answering.
 *
 * A refused typed question goes back in the composer, so nothing typed
 * is lost. A refused retry stays where it is on screen instead, and the
 * composer is left alone: asking again must not copy the question into
 * it, or wipe what the person had started typing.
 */
export function useAskFlow(conversationId: string | null) {
  const ask = useAsk();
  const waitSeconds = useAskWait();
  const [draft, setDraft] = useState("");
  const [rejection, setRejection] = useState<Rejection | null>(null);

  const send = useCallback(
    (question: string, options: { retry?: boolean } = {}) => {
      const retry = options.retry ?? false;
      setRejection(null);
      if (!retry) setDraft("");
      return ask({
        question,
        conversationId,
        onRejected: (error) => {
          setRejection({ error, retry });
          if (!retry) setDraft((current) => (current.trim() ? current : question));
        },
      });
    },
    [ask, conversationId],
  );

  const dismiss = useCallback(() => setRejection(null), []);

  // Asking again a question that waits on a contact-details choice needs
  // no notice: the choice itself appears in place.
  const notice =
    rejection && !(rejection.retry && rejection.error.code === "conflict") ? rejection.error : null;

  return {
    draft,
    setDraft,
    send,
    rejection: rejection?.error ?? null,
    notice,
    dismiss,
    waitSeconds,
  };
}
