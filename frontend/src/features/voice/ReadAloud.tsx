import { Square, Volume2 } from "lucide-react";
import { useEffect, useState, type RefObject } from "react";

import { Button, useToast } from "@/ui";

import { useReadAloudMode } from "./preference";
import { speechFrom } from "./speech-text";
import { speak, stopSpeaking, useCanSpeak, useSpeaking } from "./speech";

const ASK_FOR_MS = 8000;

/**
 * Reads one answer aloud, or stops. Shown only when the person turned
 * it on (Account) and the browser has a voice that stays on the device.
 */
export function ReadAloud(props: ReadAloudProps) {
  const on = useReadAloudMode() === "on";
  return useCanSpeak() && on ? <ReadAloudButton {...props} /> : null;
}

interface ReadAloudProps {
  id: string;
  /** The answer on the screen. */
  answer: RefObject<HTMLElement | null>;
  /** About people, or with contact details: check before saying it in
   * a shared room. */
  sensitive: boolean;
}

function ReadAloudButton({ id, answer, sensitive }: ReadAloudProps) {
  const toast = useToast();
  const reading = useSpeaking() === id;
  const [asking, setAsking] = useState(false);

  // Leaving the answer stops it.
  useEffect(() => () => stopSpeaking(id), [id]);
  useEffect(() => {
    if (!asking) return;
    const timer = setTimeout(() => setAsking(false), ASK_FOR_MS);
    return () => clearTimeout(timer);
  }, [asking]);

  function press() {
    if (reading) return stopSpeaking(id);
    if (sensitive && !asking) return setAsking(true);
    setAsking(false);
    if (!answer.current) return;
    speak(id, speechFrom(answer.current), () =>
      toast({
        tone: "trouble",
        title: "Couldn’t read the answer aloud",
        description: "The browser’s voice stopped. Try again.",
      }),
    );
  }

  return (
    <>
      <Button
        size="sm"
        variant="ghost"
        icon={
          reading ? (
            <Square aria-hidden="true" className="size-3.5" fill="currentColor" />
          ) : (
            <Volume2 aria-hidden="true" className="size-4" />
          )
        }
        onClick={press}
      >
        {reading ? "Stop reading" : asking ? "Others may hear this. Read it?" : "Read aloud"}
      </Button>
      <span role="status" className="sr-only">
        {asking && "This answer is about people. Others may hear it. Press again to read it aloud."}
      </span>
    </>
  );
}
