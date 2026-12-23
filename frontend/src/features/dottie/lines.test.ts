import { AGENT_LINES, LINES, pickLine } from "./lines";

const ALL = [...Object.values(LINES), ...Object.values(AGENT_LINES)].flat();

describe("Dottie's script", () => {
  it.each(ALL)("keeps to the rules: %s", (line) => {
    // Fits over the question box.
    expect(line.length).toBeLessThanOrEqual(52);
    // No figures, and no words that vouch for or judge an answer.
    expect(line).not.toMatch(/[\d₹$%]/);
    expect(line).not.toMatch(
      /\b(correct|accurate|right answer|verified|guarantee|profit|loss|salary|pay|dear|honey|darling|sweet\w*)\b/i,
    );
  });

  it("says nothing twice, and has more than one line for every moment", () => {
    expect(new Set(ALL).size).toBe(ALL.length);
    for (const lines of [...Object.values(LINES), ...Object.values(AGENT_LINES)]) {
      expect(lines.length).toBeGreaterThan(1);
    }
  });

  it("has nothing to say about HR", () => {
    expect(AGENT_LINES.hr).toBeUndefined();
  });

  it("keeps the same line for the same seed, and uses them all", () => {
    expect(pickLine(LINES.done, "a")).toBe(pickLine(LINES.done, "a"));
    const seen = new Set(Array.from({ length: 60 }, (_, n) => pickLine(LINES.done, `turn-${n}`)));
    expect(seen.size).toBe(LINES.done.length);
  });
});
