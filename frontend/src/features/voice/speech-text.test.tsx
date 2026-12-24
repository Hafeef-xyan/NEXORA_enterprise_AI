import { render } from "@testing-library/react";

import { Markdown } from "@/features/assistant/Markdown";

import { speechFrom, spoken } from "./speech-text";

const hear = (markdown: string) => speechFrom(render(<Markdown>{markdown}</Markdown>).container);

describe("spoken", () => {
  it.each([
    ["₹ 42.6 L", "42.6 lakh rupees"],
    ["₹12,34,567.50 in total", "1234567.50 rupees in total"],
    ["INR 1,240", "1240 rupees"],
    ["-₹500 and ₹-500", "minus 500 rupees and minus 500 rupees"],
    ["₹3.2 Cr", "3.2 crore rupees"],
    ["₹500-₹600 or ₹1.5 L – ₹2 L", "500 rupees to 600 rupees or 1.5 lakh rupees to 2 lakh rupees"],
    ["₹1.2 lakh crore", "1.2 lakh crore rupees"],
    ["Branches 10,20,30", "Branches 10,20,30"],
    ["₹500 Late fee", "500 rupees Late fee"],
    ["1,240 units, 980 left", "1240 units, 980 left"],
    ["From 2017-01-31 on", "From 31 January 2017 on"],
    ["Order 2017-99-31", "Order 2017-99-31"],
    ["You get 18 days [Source 1].", "You get 18 days."],
    ["Ask your manager (Sources 1, 3).", "Ask your manager."],
    ["Growth was 3.5% in 2017", "Growth was 3.5% in 2017"],
  ])("%s", (written, heard) => {
    expect(spoken(written)).toBe(heard);
  });
});

describe("speechFrom", () => {
  it("reads an answer as shown, without marks", () => {
    expect(
      hear(
        [
          "## Leave",
          "You get **18 days** a [year](https://example.com).",
          "",
          "- Earned leave",
          "- Other leave:",
          "  - Sick leave",
          "",
          "| Branch | Revenue | Units |",
          "| --- | --- | --- |",
          "| Kochi | ₹ 42.6 L | 1,240 |",
          "| Pune | ₹ 31.2 L | |",
        ].join("\n"),
      ),
    ).toEqual([
      "Leave",
      "You get 18 days a year.",
      "Earned leave",
      "Other leave:",
      "Sick leave",
      "Kochi: Revenue 42.6 lakh rupees, Units 1240",
      "Pune: Revenue 31.2 lakh rupees",
    ]);
  });

  it("cuts long text between sentences and loses nothing", () => {
    const text = Array.from({ length: 12 }, (_, n) => `Sentence ${n} is about stock.`).join(" ");
    const pieces = hear(text);
    expect(pieces.length).toBeGreaterThan(1);
    for (const piece of pieces) {
      expect(piece.length).toBeLessThanOrEqual(220);
      expect(piece).toMatch(/\.$/);
    }
    expect(pieces.join(" ")).toBe(text);
    // Not even without a place to cut.
    expect(hear("x".repeat(500)).join("")).toBe("x".repeat(500));
  });
});
