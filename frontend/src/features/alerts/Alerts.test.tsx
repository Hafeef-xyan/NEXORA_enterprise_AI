import { act, screen, waitFor, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";

import { queryClient } from "@/app/queryClient";
import { axeViolations } from "@/test/axe";
import { ALERTS } from "@/test/fake-alerts";
import { apiError, fakeBackend } from "@/test/fake-backend";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";
import { server } from "@/test/server";

import { describe as words, headline, type Alert, type Alerts } from "./alerts";
import { watchKey } from "./watch";

const person = userWithRole("sales");
const plain = (text: string) => text.replaceAll("\u00a0", " ");

/** The server, and the low-stock levels it was asked about. */
function serve(alerts: () => Partial<Alerts> = () => ({})) {
  const levels: number[] = [];
  fakeBackend({ signedInAs: person });
  server.use(
    http.get("*/api/v1/insights/alerts", ({ request }) => {
      const level = Number(new URL(request.url).searchParams.get("low_stock_units"));
      levels.push(level);
      return HttpResponse.json({ ...ALERTS, low_stock_units: level, ...alerts() });
    }),
  );
  return levels;
}

const menuLink = () =>
  within(screen.getByRole("navigation", { name: "Main" })).getByRole("link", { name: /^Alerts/ });

describe("alerts in words", () => {
  const alert = (change: Partial<Alert>) => ({ ...ALERTS.alerts[0]!, ...change });
  it.each<[Partial<Alert>, string]>([
    [{ count: 6 }, "6 warehouse items have fewer than 25 units left."],
    [{ count: 1 }, "1 warehouse item has fewer than 25 units left."],
    [
      { rule: "production_late", count: 1 },
      "1 production order is past the end date and not finished.",
    ],
    [
      { rule: "orders_waiting", count: 7, amount: 307_293 },
      "7 orders placed one to two weeks ago are still pending, worth ₹3.07 L.",
    ],
    [
      { rule: "invoices_overdue", count: 21, amount: 769_403 },
      "21 invoices became overdue in the last week, with ₹7.69 L still to come in.",
    ],
    [
      { rule: "bills_due", count: 1, amount: 56_883 },
      "1 bill is due within a week, with ₹56,883 still to pay.",
    ],
  ])("%#", (change, text) => {
    expect(plain(headline(alert(change), 25))).toBe(text);
  });

  it("says how long stock lasts, or that it isn't selling", () => {
    const [idle, selling] = ALERTS.alerts[0]!.records;
    expect(words("low_stock", idle!)[1]).toBe("21 left, none sold in the last 30 days");
    expect(words("low_stock", selling!)[1]).toBe("31 left, about 232 days at the current pace");
  });
});

describe("alerts", () => {
  it("are news on the home screen and in the menu until seen", async () => {
    let more = false;
    serve(() =>
      more
        ? { alerts: [{ ...ALERTS.alerts[1]!, count: 2, ids: [7733, 7800] }] }
        : { alerts: ALERTS.alerts },
    );
    const { user, router } = renderApp("/");
    const news = await screen.findByRole("link", {
      name: /6 warehouse items have .* And 1 more alert/,
    });
    await waitFor(() => expect(menuLink()).toHaveAccessibleName("Alerts 2 new"));
    expect(document.querySelector('svg[data-mood="noticed"]')).not.toBeNull();

    await user.click(news);
    const stock = await screen.findByRole("region", { name: /Low stock/ });
    expect(within(stock).getByText("New")).toBeVisible();
    expect(within(stock).getByText("And 4 more.")).toBeVisible();
    expect(await axeViolations()).toEqual([]);
    await waitFor(() => expect(menuLink()).toHaveAccessibleName("Alerts"));

    await router.navigate({ to: "/" });
    await screen.findByRole("textbox", { name: "Ask NEXORA" });
    expect(screen.queryByRole("link", { name: /6 warehouse items have/ })).toBeNull();

    // At the next check, one more record is news again.
    more = true;
    await act(() => queryClient.invalidateQueries({ queryKey: ["insights", "alerts"] }));
    await waitFor(() => expect(menuLink()).toHaveAccessibleName("Alerts 1 new"));
  });

  it("can be put off, and come back", async () => {
    serve();
    const { user } = renderApp("/alerts");
    await user.click(await screen.findByRole("button", { name: "Put off Low stock" }));
    await user.click(await screen.findByRole("menuitem", { name: "For a week" }));
    await waitFor(() => expect(screen.queryByRole("region", { name: /Low stock/ })).toBeNull());

    const away = within(screen.getByRole("region", { name: "Put off" }));
    await user.click(away.getByRole("button", { name: "Show Low stock now" }));
    expect(await screen.findByRole("region", { name: /Low stock/ })).toBeVisible();
  });

  it("return by themselves once their time is up", async () => {
    serve();
    localStorage.setItem(
      watchKey(person.user_id),
      JSON.stringify({ snoozed: { low_stock: Date.now() - 1000 } }),
    );
    renderApp("/alerts");
    expect(await screen.findByRole("region", { name: /Low stock/ })).toBeVisible();
  });

  it("follow what the person chose to watch", async () => {
    const levels = serve();
    const { user } = renderApp("/alerts");
    await user.selectOptions(
      await screen.findByRole("combobox", { name: "Low stock means" }),
      "Fewer than 25 units",
    );
    expect(await screen.findByText(/fewer than 25 units left/)).toBeVisible();
    expect(levels).toEqual([50, 25]);

    // Only the rules this role has.
    expect(screen.getAllByRole("checkbox")).toHaveLength(2);
    await user.click(screen.getByRole("checkbox", { name: /Low stock/ }));
    await user.click(screen.getByRole("checkbox", { name: /Orders waiting/ }));
    expect(await screen.findByText("Nothing needs your attention.")).toBeVisible();
  });

  it("survive a damaged setting", async () => {
    serve();
    localStorage.setItem(watchKey(person.user_id), "{oops");
    renderApp("/alerts");
    expect(await screen.findByRole("region", { name: /Low stock/ })).toBeVisible();
  });

  it("say when they can't be loaded, on their own page only", async () => {
    fakeBackend({ signedInAs: person });
    server.use(
      http.get("*/api/v1/insights/alerts", () => apiError(400, "bad_request", "No records.")),
    );
    const { router } = renderApp("/alerts");
    expect(await screen.findByText("The alerts didn’t load")).toBeVisible();
    await router.navigate({ to: "/" });
    await screen.findByRole("textbox", { name: "Ask NEXORA" });
    expect(screen.queryByText("The alerts didn’t load")).toBeNull();
  });
});
