import { useRef, type ComponentProps, type ReactNode } from "react";

import type { AgentId } from "@/lib/agents";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { EmptyState } from "@/ui";
import { Dottie, type DottieMood } from "@/ui/dottie";

import { useDottieMode } from "./preference";
import { useGaze } from "./useGaze";
import { useIdle } from "./useIdle";

/** The places Dottie appears. Each one follows the person's setting, so
 * a screen says only where she belongs and how she feels. */

const DOZE_AFTER_MS = 3 * 60_000;
/** Moods she may nod off from: nothing runs and nothing is asked of the
 * person. */
const RESTING: ReadonlySet<DottieMood> = new Set(["hello", "listening", "delighted"]);

function useDozing(mood: DottieMood): DottieMood {
  return useIdle(DOZE_AFTER_MS, RESTING.has(mood)) ? "dozing" : mood;
}

/** Beside the greeting on the home screen. Full only. */
export function DottieGreeter({ mood }: { mood: DottieMood }) {
  return useDottieMode() === "full" ? <Greeter mood={mood} /> : null;
}

function Greeter({ mood }: { mood: DottieMood }) {
  const ref = useRef<SVGSVGElement | null>(null);
  useGaze(ref);
  return (
    <div className="w-20 shrink-0 sm:w-36">
      <Dottie ref={ref} size="stage" mood={useDozing(mood)} />
    </div>
  );
}

/** Beside the question box, with the box as children. */
export function DottieBeside({
  mood,
  agents,
  quietOnly = false,
  children,
}: {
  mood: DottieMood;
  agents?: readonly AgentId[];
  /** She is elsewhere on this screen when shown in full. */
  quietOnly?: boolean;
  children: ReactNode;
}) {
  const mode = useDottieMode();
  const shown = mode === "quiet" || (mode === "full" && !quietOnly);
  return (
    <div className="flex items-end gap-2">
      {shown && <Perch mood={mood} agents={agents} quiet={mode === "quiet"} />}
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}

function Perch({
  mood: awake,
  agents,
  quiet,
}: {
  mood: DottieMood;
  agents?: readonly AgentId[];
  quiet: boolean;
}) {
  const mood = useDozing(awake);
  const roomy = useMediaQuery("(min-width: 40rem)");
  if (quiet || !roomy) return <Dottie size="peek" mood={mood} still={quiet} className="mb-0.5" />;
  return (
    // She stands taller than the box, so she pokes out above the bar.
    <div className="pointer-events-none -mt-8 -ml-2 w-20 shrink-0">
      <Dottie size="stage" mood={mood} agents={agents} />
    </div>
  );
}

/** Above an error or a dead end. Full only. */
export function DottieArt({ mood }: { mood: DottieMood }) {
  return useDottieMode() === "full" ? <Dottie mood={mood} /> : null;
}

/** An empty state with Dottie in place of its icon, when shown in full. */
export function DottieEmptyState({
  mood,
  ...props
}: { mood: DottieMood } & Omit<ComponentProps<typeof EmptyState>, "art">) {
  const full = useDottieMode() === "full";
  return <EmptyState {...props} art={full ? <Dottie mood={mood} /> : undefined} />;
}
