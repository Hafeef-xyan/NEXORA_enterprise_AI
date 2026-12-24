import { act, render } from "@testing-library/react";
import { useRef } from "react";

import { laneDot, useErrands, type Errand } from "./useErrands";

interface Flight {
  element: Element;
  onfinish: (() => void) | null;
}
let flights: Flight[] = [];
let reducedMotion = false;
let covered = false;

function Screen({ errand }: { errand?: Errand }) {
  const ref = useRef<HTMLDivElement | null>(null);
  useErrands(ref, errand);
  return (
    <>
      <div ref={ref} />
      {errand?.lanes.map((lane) => (
        <i key={lane.agent} {...laneDot(errand.id, lane.agent)} />
      ))}
    </>
  );
}

const errand = (statuses: Record<string, string>, startedAt = Date.now(), id = "t1"): Errand => ({
  id,
  lanes: Object.entries(statuses).map(([agent, status]) => ({ agent, status, startedAt })),
});
const flying = () =>
  [...document.querySelectorAll<HTMLElement>("[data-errand]")].map(
    (dot) => `${dot.dataset.errand} ${dot.className.split("agent-")[1]}`,
  );
const settle = () => act(() => vi.advanceTimersByTime(50));

function show(first?: Errand) {
  const view = render(<Screen errand={first} />);
  settle();
  return {
    ...view,
    next(errand?: Errand) {
      view.rerender(<Screen errand={errand} />);
      settle();
    },
  };
}

beforeEach(() => {
  flights = [];
  reducedMotion = false;
  covered = false;
  vi.useFakeTimers();
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(new DOMRect(10, 10, 8, 8));
  const real = window.matchMedia;
  vi.spyOn(window, "matchMedia").mockImplementation((query) => ({
    ...real(query),
    matches: query.includes("reduced-motion") && reducedMotion,
  }));
  // jsdom has no layout and no animations.
  const lanes = () => [...document.querySelectorAll("[data-lane-dot]")];
  let asked = 0;
  document.elementFromPoint = () =>
    covered ? document.body : (lanes()[asked++ % lanes().length] ?? null);
  Element.prototype.animate = function (this: Element) {
    const flight: Flight = { element: this, onfinish: null };
    flights.push(flight);
    return flight as unknown as Animation;
  };
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  Reflect.deleteProperty(document, "elementFromPoint");
  Reflect.deleteProperty(Element.prototype, "animate");
});

describe("Dottie's dots", () => {
  it("fly out as agents start, land, and come back when they deliver", () => {
    const screen = show(errand({ sales: "waiting", inventory: "waiting" }));
    expect(flying()).toEqual([]);

    screen.next(errand({ sales: "working", inventory: "working" }));
    expect(flying()).toEqual(["out sales", "out inventory"]);
    for (const dot of document.querySelectorAll("[data-errand]")) {
      expect(dot).toHaveAttribute("aria-hidden", "true");
    }
    act(() => flights.slice().forEach((flight) => flight.onfinish?.()));
    expect(flying()).toEqual([]);

    // One delivers; the other is still out, and nothing flies twice.
    screen.next(errand({ sales: "done", inventory: "working" }));
    expect(flying()).toEqual(["back sales"]);
  });

  it.each(["failed", "stopped"])("bring nothing back from an agent that %s", (status) => {
    const screen = show(errand({ sales: "working" }));
    act(() => flights.slice().forEach((flight) => flight.onfinish?.()));
    screen.next(errand({ sales: status }));
    expect(flying()).toEqual([]);
  });

  it("stay put for an agent that left long ago, or an answer already done", () => {
    show(errand({ sales: "working", finance: "done" }, Date.now() - 20_000));
    expect(flying()).toEqual([]);
  });

  it("stay put when the person asked for less motion, or the lane is out of sight", () => {
    reducedMotion = true;
    show(errand({ sales: "working" })).unmount();
    expect(flights).toEqual([]);

    reducedMotion = false;
    covered = true;
    show(errand({ sales: "working" }));
    expect(flights).toEqual([]);
  });

  it("do not mix up two questions, and leave with the screen", () => {
    const screen = show(errand({ sales: "working" }));
    act(() => flights.slice().forEach((flight) => flight.onfinish?.()));
    screen.next(errand({ sales: "done" }, Date.now(), "t2"));
    expect(flying()).toEqual([]);

    screen.next(errand({ sales: "working" }, Date.now(), "t3"));
    expect(flying()).toEqual(["out sales"]);
    screen.unmount();
    expect(flying()).toEqual([]);
  });
});
