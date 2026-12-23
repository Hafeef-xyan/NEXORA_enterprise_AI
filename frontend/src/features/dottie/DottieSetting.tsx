import { SegmentedControl, type SegmentOption } from "@/ui";

import { setDottieMode, useDottieMode, type DottieMode } from "./preference";

const OPTIONS: ReadonlyArray<SegmentOption<DottieMode>> = [
  { value: "full", label: "Full" },
  { value: "quiet", label: "Quiet" },
  { value: "off", label: "Off" },
];

const MEANING: Record<DottieMode, string> = {
  full: "She greets you, acts out what NEXORA is doing, says a few words, and turns up on empty and error screens.",
  quiet: "Only her face, beside the question box. It changes with the answer but never moves.",
  off: "She doesn’t appear. Nothing else changes.",
};

/** How much of Dottie this person wants to see. */
export function DottieSetting() {
  const mode = useDottieMode();
  return (
    <div className="flex flex-col items-start gap-2.5">
      <SegmentedControl label="Dottie" value={mode} onChange={setDottieMode} options={OPTIONS} />
      <p className="text-ui text-ink-2" aria-live="polite">
        {MEANING[mode]}
      </p>
    </div>
  );
}
