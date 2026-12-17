import { inrAxis, inrExact, inrShort, outsideSpan, periodOf, share, yearsIn } from "./insights";

const nb = (text: string) => text.replace(" ", "\u00a0");

describe("periods", () => {
  it("covers a whole year or quarter, with each month's real last day", () => {
    expect(periodOf(2017, "year")).toMatchObject({ start: "2017-01-01", end: "2017-12-31" });
    expect(periodOf(2016, "q1")).toMatchObject({ start: "2016-01-01", end: "2016-03-31" });
    expect(periodOf(2017, "q2")).toMatchObject({
      start: "2017-04-01",
      end: "2017-06-30",
      label: "Q2 2017",
    });
    expect(periodOf(2017, "q4").end).toBe("2017-12-31");
  });

  it("knows when a period reaches past the sample data", () => {
    const span = { first: "2016-08-01", last: "2018-08-31" };
    expect(outsideSpan(periodOf(2017, "year"), span)).toBe(false);
    expect(outsideSpan(periodOf(2016, "year"), span)).toBe(true);
    expect(outsideSpan(periodOf(2018, "q3"), span)).toBe(true);
    expect(outsideSpan(periodOf(2018, "q2"), span)).toBe(false);
  });

  it("offers the years with data, always including the default", () => {
    expect(yearsIn({ first: "2016-08-01", last: "2018-08-31" })).toEqual([2016, 2017, 2018]);
    expect(yearsIn(undefined)).toEqual([2017]);
  });
});

describe("money", () => {
  it("reads in crore and lakh with three significant figures", () => {
    expect(inrShort(65_181_882.2)).toBe(nb("₹6.52 Cr"));
    expect(inrShort(112_584_574.91)).toBe(nb("₹11.3 Cr"));
    expect(inrShort(1_090_000)).toBe(nb("₹10.9 L"));
    expect(inrShort(406_000)).toBe(nb("₹4.06 L"));
    expect(inrShort(57_734.17)).toBe("₹57,734");
    expect(inrShort(-41_007_787)).toBe(nb("−₹4.10 Cr"));
  });

  it("keeps the unit with its number, so a tile never splits it", () => {
    expect(inrShort(65_181_882.2)).not.toContain(" ");
  });

  it("writes exact amounts the way chat answers do", () => {
    expect(inrExact(2_675_711.04)).toBe("₹2,675,711.04");
    expect(inrExact(804_697)).toBe("₹804,697.00");
  });

  it("keeps axis labels short", () => {
    expect([0, 2e5, 2.5e6, 2e7, 5000].map(inrAxis)).toEqual(["0", "₹2 L", "₹25 L", "₹2 Cr", "₹5k"]);
  });

  it("gives shares one decimal under 10%", () => {
    expect(share(80, 100)).toBe("80%");
    expect(share(4.56, 100)).toBe("4.6%");
    expect(share(1, 0)).toBe("—");
  });
});
