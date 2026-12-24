import { Square, Volume2 } from "lucide-react";
import { useEffect } from "react";

import { Button, SegmentedControl, type SegmentOption } from "@/ui";

import { setReadAloudMode, useReadAloudMode, type ReadAloudMode } from "./preference";
import { speak, stopSpeaking, useCanSpeak, useSpeaking } from "./speech";

const OPTIONS: ReadonlyArray<SegmentOption<ReadAloudMode>> = [
  { value: "off", label: "Off" },
  { value: "on", label: "On" },
];

const SAMPLE = "sample";
const SAMPLE_LINES = ["Hello. This is how I read an answer.", "Press stop whenever you like."];

/** Turns the Read aloud button on answers on or off. */
export function ReadAloudSetting() {
  const mode = useReadAloudMode();
  const canSpeak = useCanSpeak();
  const playing = useSpeaking() === SAMPLE;
  useEffect(() => () => stopSpeaking(SAMPLE), []);

  function choose(next: ReadAloudMode) {
    if (next === "off") stopSpeaking();
    setReadAloudMode(next);
  }

  return (
    <div className="flex flex-col items-start gap-2.5">
      <SegmentedControl label="Read aloud" value={mode} onChange={choose} options={OPTIONS} />
      <p className="text-ui text-ink-2" aria-live="polite">
        {mode === "off"
          ? "Answers have no Read aloud button."
          : canSpeak
            ? "Answers get a Read aloud button. Nothing is read until you press it."
            : "This browser has no English voice that works on your device, so answers can’t be read aloud here."}
      </p>
      {mode === "on" && canSpeak && (
        <Button
          size="sm"
          icon={
            playing ? (
              <Square aria-hidden="true" className="size-3.5" fill="currentColor" />
            ) : (
              <Volume2 aria-hidden="true" className="size-4" />
            )
          }
          onClick={() => (playing ? stopSpeaking(SAMPLE) : speak(SAMPLE, SAMPLE_LINES))}
        >
          {playing ? "Stop" : "Hear the voice"}
        </Button>
      )}
    </div>
  );
}
