import { Mic } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from "react";

import { api, unwrap } from "@/lib/api/client";
import { isAbortError, toApiError } from "@/lib/api/errors";
import { Button, Spinner, useToast } from "@/ui";

import { setListening } from "./listening";
import { startRecording, type Recording } from "./recorder";
import { stopSpeaking } from "./speech";

/** A shorter press is a tap: it keeps listening until the next one, for
 * anyone who can't or won't hold a button down. */
const TAP_MS = 350;

type Phase = "idle" | "starting" | "listening" | "working";

const LABELS: Record<Phase, string> = {
  idle: "Hold to talk",
  starting: "Turning the microphone on",
  listening: "Stop listening",
  working: "Turning your words into text",
};

/** What a failed start means for the person. */
function microphoneProblem(error: unknown): { title: string; description: string } {
  const name = error instanceof DOMException ? error.name : "";
  if (name === "NotAllowedError" || name === "SecurityError") {
    return {
      title: "The microphone is blocked",
      description: "Allow it for this site in your browser’s settings, then try again.",
    };
  }
  if (name === "NotFoundError") {
    return { title: "No microphone found", description: "Connect one, then try again." };
  }
  return {
    title: "Couldn’t use the microphone",
    description: "Another app may be using it. You can still type your question.",
  };
}

/**
 * Hold (or tap, and tap again) to say a question. The words go to the
 * question box to check; nothing is ever sent by itself.
 */
export default function HoldToTalk({
  maxSeconds,
  onText,
}: {
  maxSeconds: number;
  onText: (text: string) => void;
}) {
  const toast = useToast();
  const [phase, setPhase] = useState<Phase>("idle");
  const [seconds, setSeconds] = useState(0);
  /** The recording under way. Replaced or cleared to abandon it. */
  const session = useRef<{ recording?: Recording; request: AbortController } | null>(null);
  const pressedAt = useRef<number | null>(null);
  const pointerPress = useRef(false);

  const cancel = useCallback(() => {
    session.current?.recording?.cancel();
    session.current?.request.abort();
    session.current = null;
    pressedAt.current = null;
    setListening(false);
    setPhase("idle");
  }, []);

  async function start() {
    // She must not hear herself reading.
    stopSpeaking();
    const own = { request: new AbortController() } as NonNullable<typeof session.current>;
    session.current = own;
    setSeconds(0);
    setPhase("starting");
    try {
      const recording = await startRecording();
      // Cancelled while the browser was asking for permission.
      if (session.current !== own) return recording.cancel();
      own.recording = recording;
      setListening(true);
      setPhase("listening");
    } catch (error) {
      if (session.current !== own) return;
      cancel();
      toast({ tone: "trouble", ...microphoneProblem(error) });
    }
  }

  const finish = useCallback(async () => {
    const own = session.current;
    if (!own?.recording) return;
    const { recording } = own;
    own.recording = undefined;
    pressedAt.current = null;
    setListening(false);
    setPhase("working");
    try {
      const wav = await recording.finish();
      const { text } = await unwrap(
        api.POST("/api/v1/speech/transcribe", {
          body: wav as unknown as string,
          bodySerializer: (body) => body,
          headers: { "Content-Type": "audio/wav" },
          signal: own.request.signal,
        }),
      );
      if (session.current !== own) return;
      if (text) onText(text);
      else toast({ title: "Nothing heard", description: "Hold the button while you speak." });
    } catch (error) {
      if (session.current !== own || isAbortError(error)) return;
      toast({
        tone: "trouble",
        title: "Couldn’t turn that into text",
        description: toApiError(error).message,
      });
    }
    session.current = null;
    setPhase("idle");
  }, [onText, toast]);

  function press() {
    if (phase === "listening") void finish();
    else if (phase === "idle") {
      pressedAt.current = Date.now();
      void start();
    }
  }

  function letGo() {
    const at = pressedAt.current;
    pressedAt.current = null;
    // Let go while the browser asked for permission: that wasn't a
    // hold, so it listens until the next press.
    if (at !== null && phase === "listening" && Date.now() - at >= TAP_MS) void finish();
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Escape" && phase !== "idle") {
      event.preventDefault();
      event.stopPropagation();
      cancel();
    } else if (event.key === " " || event.key === "Enter") {
      event.preventDefault();
      if (!event.repeat) press();
    }
  }

  // Count, and stop at the longest recording the server takes.
  useEffect(() => {
    if (phase !== "listening") return;
    const started = Date.now();
    const timer = setInterval(() => {
      const passed = (Date.now() - started) / 1000;
      setSeconds(Math.floor(passed));
      if (passed >= maxSeconds - 0.5) void finish();
    }, 100);
    return () => clearInterval(timer);
  }, [phase, maxSeconds, finish]);

  // Never listens unseen.
  useEffect(() => {
    const onHide = () => {
      if (document.hidden && session.current) cancel();
    };
    document.addEventListener("visibilitychange", onHide);
    return () => document.removeEventListener("visibilitychange", onHide);
  }, [cancel]);
  useEffect(() => cancel, [cancel]);

  const listening = phase === "listening";
  return (
    <>
      <Button
        variant={listening ? "danger" : "ghost"}
        aria-label={LABELS[phase]}
        aria-busy={phase === "working" || undefined}
        title={
          phase === "idle"
            ? "Hold to talk. You check the words before sending; the recording isn’t kept."
            : LABELS[phase]
        }
        className="touch-none px-2.5 tabular-nums select-none"
        icon={
          phase === "working" ? (
            <Spinner />
          ) : (
            <Mic aria-hidden="true" className="size-4" fill={listening ? "currentColor" : "none"} />
          )
        }
        onPointerDown={(event) => {
          if (event.button !== 0) return;
          pointerPress.current = true;
          press();
          try {
            // Letting go counts wherever the finger ends up.
            event.currentTarget.setPointerCapture(event.pointerId);
          } catch {
            // Already lifted: a tap.
          }
        }}
        onPointerUp={letGo}
        onPointerCancel={cancel}
        onContextMenu={(event) => event.preventDefault()}
        onKeyDown={onKeyDown}
        onKeyUp={(event) => {
          if (event.key !== " " && event.key !== "Enter") return;
          event.preventDefault();
          letGo();
        }}
        onClick={() => {
          // Screen readers and voice control click without a press.
          if (!pointerPress.current) {
            press();
            pressedAt.current = null;
          }
          pointerPress.current = false;
        }}
      >
        {listening && `0:${String(seconds).padStart(2, "0")}`}
      </Button>
      <span role="status" className="sr-only">
        {listening && "Listening. Press Escape to cancel."}
        {phase === "working" && "Turning your words into text."}
      </span>
    </>
  );
}
