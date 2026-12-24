import { useQuery } from "@tanstack/react-query";
import { lazy, Suspense } from "react";

import { api, unwrap } from "@/lib/api/client";

// Recording code loads only where it can be used.
const HoldToTalk = lazy(() => import("./HoldToTalk"));

/** Browsers offer the microphone only on HTTPS and localhost. */
const canRecord = () =>
  typeof MediaRecorder !== "undefined" && Boolean(navigator.mediaDevices?.getUserMedia);

/** Hold to talk, where the browser can record and the server can turn
 * speech into text. Otherwise nothing: typing always works. */
export function TalkButton({ onText }: { onText: (text: string) => void }) {
  const speech = useQuery({
    queryKey: ["speech"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/speech", { signal })),
    enabled: canRecord(),
    staleTime: Infinity,
    retry: false,
  });
  if (!speech.data?.available) return null;
  return (
    <Suspense fallback={null}>
      <HoldToTalk maxSeconds={speech.data.max_seconds} onText={onText} />
    </Suspense>
  );
}
