import type { Alerts } from "@/features/alerts/alerts";

/** GET /insights/alerts, as the server answers for the sample data. */
export const ALERTS: Alerts = {
  as_of: "2018-08-31",
  up_to_date: false,
  branches_covered: "all branches",
  low_stock_units: 50,
  rules: ["low_stock", "orders_waiting"],
  alerts: [
    {
      rule: "low_stock",
      area: "inventory",
      count: 6,
      amount: null,
      ids: [62, 13, 29, 30, 31, 32],
      records: [
        {
          id: 62,
          name: "Nova X2 Plus Smartphone",
          branch: "Kozhikode Branch",
          quantity: 21,
          days_left: null,
        },
        {
          id: 13,
          name: "NexPro Ultrabook",
          branch: "Kochi Main Branch",
          quantity: 31,
          days_left: 232,
        },
      ],
    },
    {
      rule: "orders_waiting",
      area: "sales",
      count: 1,
      amount: 64_071,
      ids: [7733],
      records: [{ id: 7733, branch: "Chennai Branch", amount: 64_071, day: "2018-08-18" }],
    },
  ],
};

export const NO_ALERTS: Alerts = { ...ALERTS, alerts: [] };
