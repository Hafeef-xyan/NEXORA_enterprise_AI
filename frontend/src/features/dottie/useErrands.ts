import { useEffect, useRef, type RefObject } from "react";

import { findAgent } from "@/lib/agents";

/** The agents Dottie has out for one question. */
export interface Errand {
  /** The question's turn. */
  id: string;
  lanes: ReadonlyArray<{ agent: string; status: string; startedAt: number | null }>;
}

/** Marks an agent's dot on the screen as a place her dots fly to. */
export const laneDot = (turnId: string, agent: string) => ({
  "data-lane-dot": `${turnId}:${agent}`,
});

/** An agent that started longer ago than this has already left: the
 * person came back to a question that was running. */
const JUST_STARTED_MS = 1500;
const STAGGER_MS = 110;
const DOT_PX = 10;

interface Point {
  x: number;
  y: number;
}

const middle = (rect: DOMRect): Point => ({
  x: rect.left + rect.width / 2,
  y: rect.top + rect.height / 2,
});

/** The agent's dot as the person sees it: the run trace when it shows,
 * else the one under the question. Null when both are out of sight. */
function visibleDot(turnId: string, agent: string): Element | null {
  const key = CSS.escape(`${turnId}:${agent}`);
  const dots = [...document.querySelectorAll(`[data-lane-dot="${key}"]`)];
  return (
    dots.findLast((dot) => {
      const rect = dot.getBoundingClientRect();
      if (rect.width === 0) return false;
      const { x, y } = middle(rect);
      return document.elementFromPoint(x, y) === dot;
    }) ?? null
  );
}

/** Points along an arc that rises between the two ends. */
function arc(from: Point, to: Point): Keyframe[] {
  const distance = Math.hypot(to.x - from.x, to.y - from.y);
  const bend = {
    x: (from.x + to.x) / 2,
    y: Math.min(from.y, to.y) - Math.min(120, distance * 0.25),
  };
  const steps = 14;
  return Array.from({ length: steps + 1 }, (_, step) => {
    const t = step / steps;
    const at = (axis: "x" | "y") =>
      (1 - t) ** 2 * from[axis] + 2 * t * (1 - t) * bend[axis] + t ** 2 * to[axis] - DOT_PX / 2;
    return { transform: `translate(${at("x").toFixed(1)}px, ${at("y").toFixed(1)}px)` };
  });
}

/**
 * Sends a dot from Dottie to each agent as it starts, and brings one
 * back when the agent delivers. An agent that failed or was stopped
 * sends nothing back.
 *
 * Only a flourish: the lanes say the same in words. So a flight is
 * skipped when the person asked for less motion, the tab is hidden, or
 * the agent's lane is out of sight.
 */
export function useErrands(dottie: RefObject<Element | null>, errand: Errand | undefined): void {
  const seen = useRef<{ id: string; statuses: Map<string, string> } | null>(null);
  const cleanups = useRef(new Set<() => void>());

  useEffect(() => {
    const before = seen.current?.id === errand?.id ? seen.current?.statuses : undefined;
    seen.current = errand
      ? { id: errand.id, statuses: new Map(errand.lanes.map((lane) => [lane.agent, lane.status])) }
      : null;
    if (!errand) return;

    const flights = errand.lanes.flatMap(({ agent, status, startedAt }) => {
      const was = before?.get(agent);
      const leaves =
        status === "working" &&
        was !== "working" &&
        startedAt !== null &&
        Date.now() - startedAt < JUST_STARTED_MS;
      const returns = status === "done" && was === "working";
      return leaves || returns ? [{ agent, leaves }] : [];
    });
    if (flights.length === 0 || document.hidden) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    const pending = cleanups.current;
    // After the thread has scrolled to the newest question.
    const frame = requestAnimationFrame(() => {
      pending.delete(cancel);
      const home = dottie.current?.getBoundingClientRect();
      if (!home) return;
      const hand = { x: home.left + home.width / 2, y: home.top + home.height / 3 };
      flights.forEach(({ agent, leaves }, index) => {
        const target = visibleDot(errand.id, agent);
        if (target) fly({ agent, leaves, hand, target, delay: index * STAGGER_MS, pending });
      });
    });
    const cancel = () => cancelAnimationFrame(frame);
    pending.add(cancel);
  }, [dottie, errand]);

  // Leaving the screen takes the dots with it.
  useEffect(() => {
    const pending = cleanups.current;
    return () => {
      for (const cleanup of [...pending]) cleanup();
      pending.clear();
      seen.current = null;
    };
  }, []);
}

function fly({
  agent,
  leaves,
  hand,
  target,
  delay,
  pending,
}: {
  agent: string;
  leaves: boolean;
  hand: Point;
  target: Element;
  delay: number;
  pending: Set<() => void>;
}) {
  const lane = middle(target.getBoundingClientRect());
  const [from, to] = leaves ? [hand, lane] : [lane, hand];
  const dot = document.createElement("span");
  dot.setAttribute("aria-hidden", "true");
  dot.dataset.errand = leaves ? "out" : "back";
  dot.className = `dottie-errand ${findAgent(agent)?.dotClass ?? "bg-ink-3"}`;
  document.body.append(dot);

  const land = () => {
    pending.delete(land);
    dot.remove();
  };
  pending.add(land);

  const distance = Math.hypot(to.x - from.x, to.y - from.y);
  const flight = dot.animate(arc(from, to), {
    duration: Math.min(950, 450 + distance * 0.6),
    delay,
    easing: "cubic-bezier(0.45, 0, 0.25, 1)",
    fill: "both",
  });
  flight.onfinish = () => {
    land();
    // The lane's own dot takes the landing.
    if (leaves) {
      target.animate([{ scale: 1 }, { scale: 2 }, { scale: 1 }], {
        duration: 320,
        easing: "ease-out",
      });
    }
  };
}
