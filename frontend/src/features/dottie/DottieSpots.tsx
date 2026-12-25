import { useRef, type ComponentProps, type ReactNode } from "react";

import type { AgentId } from "@/lib/agents";
import { cx } from "@/lib/cx";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { EmptyState } from "@/ui";
import { Dottie, type DottieMood } from "@/ui/dottie";

import { LINES, pickLine } from "./lines";
import { useDottieMode } from "./preference";
import { useErrands, type Errand } from "./useErrands";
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

/**
 * What she says. Decoration like her: hidden from assistive technology,
 * because the screen already says anything that matters in words.
 */
export function DottieBubble({
  text,
  passing = false,
  toward = "left",
  className,
}: {
  text: string;
  /** Fades after a few seconds; its space stays, so nothing jumps. */
  passing?: boolean;
  /** The side she stands on: that corner points at her. */
  toward?: "left" | "right";
  className?: string;
}) {
  return (
    <p
      aria-hidden="true"
      className={cx(
        "dottie-bubble w-fit max-w-full rounded-lg bg-signal px-2.5 py-1 text-label font-medium text-signal-ink",
        toward === "left" ? "rounded-bl-none" : "rounded-br-none",
        passing && "dottie-passing",
        className,
      )}
    >
      {text}
    </p>
  );
}

/** Her hello under the greeting on the home screen: a new one each day.
 * Full only. */
export function DottieGreeting({ hidden }: { hidden: boolean }) {
  if (useDottieMode() !== "full") return null;
  const line = pickLine(LINES.greeting, new Date().toDateString());
  return (
    <DottieBubble
      text={line}
      toward="right"
      className={cx("mt-4 ml-auto", hidden && "invisible")}
    />
  );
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

/** Showing someone around, in the welcome tour. Full only. */
export function DottieGuide({ mood, agents }: { mood: DottieMood; agents?: readonly AgentId[] }) {
  if (useDottieMode() !== "full") return null;
  return (
    <div className="mx-auto w-24 sm:w-32">
      <Dottie size="stage" mood={mood} agents={agents} />
    </div>
  );
}

/** Beside the question box, with the box as children. */
export function DottieBeside({
  mood,
  agents,
  quietOnly = false,
  says,
  errand,
  children,
}: {
  mood: DottieMood;
  agents?: readonly AgentId[];
  /** She is elsewhere on this screen when shown in full. */
  quietOnly?: boolean;
  /** Her line, shown over the box when she is shown in full. */
  says?: ReactNode;
  /** The question whose agents her dots fly to, when she is shown in full. */
  errand?: Errand;
  children: ReactNode;
}) {
  const mode = useDottieMode();
  const roomy = useMediaQuery("(min-width: 40rem)");
  const shown = mode === "quiet" || (mode === "full" && !quietOnly);
  const whole = mode === "full" && !quietOnly && roomy;
  return (
    <div className="flex items-end gap-2">
      {shown && (
        <Perch mood={mood} agents={agents} whole={whole} still={mode === "quiet"} errand={errand} />
      )}
      <div className="min-w-0 flex-1">
        {/* She is taller than an empty box: a line fits in the space
            above it, and the bar keeps its height. */}
        {whole && <div className="mb-1.5 min-h-6.5">{says}</div>}
        {children}
      </div>
    </div>
  );
}

function Perch({
  mood: awake,
  agents,
  whole,
  still,
  errand,
}: {
  mood: DottieMood;
  agents?: readonly AgentId[];
  /** All of her, not only her face. */
  whole: boolean;
  still: boolean;
  errand?: Errand;
}) {
  const mood = useDozing(awake);
  const ref = useRef<SVGSVGElement | null>(null);
  useErrands(ref, whole ? errand : undefined);
  if (!whole) return <Dottie size="peek" mood={mood} still={still} className="mb-0.5" />;
  return (
    <div className="pointer-events-none -ml-2 w-20 shrink-0">
      <Dottie ref={ref} size="stage" mood={mood} agents={agents} />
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
