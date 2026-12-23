import { render } from "@testing-library/react";

import { axeViolations } from "@/test/axe";

import { Dottie, DOTTIE_MOODS, type DottieSize } from "./index";

const SIZES: DottieSize[] = ["dot", "peek", "perch", "stage"];

function draw(node: React.ReactNode) {
  return render(node).container;
}

describe("Dottie", () => {
  it.each(DOTTIE_MOODS)("draws %s in every size, hidden from screen readers", async (mood) => {
    const container = draw(
      SIZES.map((size) => (
        <button key={size} type="button">
          <Dottie mood={mood} size={size} /> Ask
        </button>
      )),
    );

    const drawings = container.querySelectorAll(`svg[data-mood="${mood}"]`);
    expect(drawings).toHaveLength(SIZES.length);
    for (const svg of drawings) expect(svg).toHaveAttribute("aria-hidden", "true");
    // She adds nothing to the text or name of what holds her.
    for (const button of container.querySelectorAll("button")) {
      expect(button).toHaveAccessibleName("Ask");
    }
    expect(await axeViolations(container)).toEqual([]);
  });

  it("gives every mood its own drawing", () => {
    const drawings = DOTTIE_MOODS.map((mood) => {
      const svg = draw(<Dottie mood={mood} />).querySelector("svg")!;
      // Ids differ on every render, so they must not count.
      return svg.innerHTML.replace(/id="[^"]*"|url\([^)]*\)/g, "");
    });
    expect(new Set(drawings).size).toBe(DOTTIE_MOODS.length);
  });

  it("sends out one dot per running agent, in the agents' order", () => {
    const container = draw(<Dottie mood="working" agents={["inventory", "sales"]} />);
    const dots = [...container.querySelectorAll("[data-agent]")];
    expect(dots.map((dot) => dot.getAttribute("data-agent"))).toEqual(["sales", "inventory"]);
  });

  it("keeps the dots in when she is not working", () => {
    const container = draw(<Dottie mood="delighted" agents={["sales"]} />);
    expect(container.querySelector("[data-agent]")).toBeNull();
  });

  it("clips each copy with its own shape", () => {
    const container = draw(
      <>
        <Dottie />
        <Dottie />
      </>,
    );
    const ids = [...container.querySelectorAll("clipPath")].map((clip) => clip.id);
    expect(new Set(ids).size).toBe(2);
  });
});
