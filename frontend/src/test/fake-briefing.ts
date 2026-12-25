import type { Briefing } from "@/features/briefing/briefing";

/** GET /insights/briefing, as the server answers for the sample data. */
export const BRIEFING: Briefing = {
  as_of: "2018-08-31",
  up_to_date: false,
  start_date: "2018-08-01",
  previous_start: "2018-07-01",
  previous_end: "2018-07-31",
  branches_covered: "all branches",
  areas: ["sales", "inventory"],
  figures: [
    { area: "sales", key: "revenue", unit: "inr", value: 19_902_539.72, previous: 16_192_294.11 },
    { area: "sales", key: "orders", unit: "count", value: 315, previous: 294 },
    {
      area: "sales",
      key: "top_branch",
      unit: "inr",
      value: 3_940_309.87,
      previous: null,
      name: "Kochi Main Branch",
    },
    { area: "inventory", key: "stock_units", unit: "count", value: 81_842, previous: null },
  ],
};
