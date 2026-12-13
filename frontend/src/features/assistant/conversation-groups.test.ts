import { groupByDay } from "./conversation-groups";

describe("groupByDay", () => {
  it("groups by local day, then by month, keeping the order", () => {
    const now = new Date(2026, 11, 13, 18, 0);
    const at = (day: number, month = 11, hour = 9) => ({
      id: `${month}-${day}`,
      updated_at: new Date(2026, month, day, hour).toISOString(),
    });

    const groups = groupByDay([at(13, 11, 0), at(12, 11, 23), at(8), at(6), at(20, 10)], now);

    expect(groups.map((group) => [group.label, group.items.map((item) => item.id)])).toEqual([
      ["Today", ["11-13"]],
      ["Yesterday", ["11-12"]],
      ["Previous 7 days", ["11-8", "11-6"]],
      [
        new Intl.DateTimeFormat(undefined, { month: "long", year: "numeric" }).format(
          new Date(2026, 10, 20),
        ),
        ["10-20"],
      ],
    ]);
  });
});
