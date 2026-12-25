import { screen, within } from "@testing-library/react";
import { http, HttpResponse } from "msw";

import { axeViolations } from "@/test/axe";
import { apiError, fakeBackend } from "@/test/fake-backend";
import { BRIEFING } from "@/test/fake-briefing";
import { DEVICE_VOICE, fakeSpeech } from "@/test/fake-speech";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";
import { server } from "@/test/server";

import { periodLabel, sentence, type Briefing, type Figure } from "./briefing";

const say = (figure: Partial<Figure>) =>
  sentence({ area: "sales", key: "orders", unit: "count", value: 0, ...figure } as Figure, "July")
    .join("")
    .replaceAll("\u00a0", " ");

describe("the briefing in words", () => {
  it.each<[Partial<Figure>, string]>([
    [
      { key: "revenue", unit: "inr", value: 19_902_539.72, previous: 16_192_294.11 },
      "Revenue was ₹1.99 Cr, 23% more than in July (₹1.62 Cr).",
    ],
    [
      { value: 294, previous: 315 },
      "294 orders were shipped or completed, 7% less than in July (315).",
    ],
    [{ value: 315, previous: 315 }, "315 orders were shipped or completed, the same as in July."],
    [
      { value: 1000, previous: 1001 },
      "1,000 orders were shipped or completed, about the same as in July (1,001).",
    ],
    // Percentages of next to nothing only sound like news.
    [{ value: 1, previous: 0 }, "1 order was shipped or completed, compared with 0 in July."],
    [
      { key: "production", value: 3, previous: 2 },
      "3 production orders started, compared with 2 in July.",
    ],
    [
      { key: "late", unit: "percent", value: 49.4, previous: 47.7 },
      "49.4% of check-ins were late, compared with 47.7% in July.",
    ],
    [
      { key: "late", unit: "percent", value: 49.4, previous: null },
      "49.4% of check-ins were late.",
    ],
  ])("%#", (figure, words) => {
    expect(say(figure)).toBe(words);
  });

  it("names a whole month, or the days of one", () => {
    expect(periodLabel("2018-08-01", "2018-08-31")).toBe("August 2018");
    expect(periodLabel("2018-08-01", "2018-08-14")).toBe("1 to 14 August 2018");
    expect(periodLabel("2018-08-01", "2018-08-01")).toBe("1 August 2018");
  });
});

function serve(briefing: Partial<Briefing> = {}) {
  server.use(
    http.get("*/api/v1/insights/briefing", () => HttpResponse.json({ ...BRIEFING, ...briefing })),
  );
}

describe("the briefing screen", () => {
  it("is offered at home, new once a day", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    serve();
    const { user, router } = renderApp("/");
    const invite = await screen.findByRole("link", { name: /Your daily briefing New today/ });
    await user.click(invite);

    const sales = within(await screen.findByRole("region", { name: "Sales" }));
    expect(sales.getAllByRole("listitem")).toHaveLength(3);
    expect(sales.getByText(/Kochi Main Branch brought in the most/)).toBeVisible();
    expect(screen.getByText(/The records end on Aug 31, 2018/)).toBeVisible();
    expect(screen.queryByRole("region", { name: "Finance" })).toBeNull();
    expect(await axeViolations()).toEqual([]);

    await router.navigate({ to: "/" });
    await screen.findByRole("link", { name: /^Your daily briefing The figures/ });
  });

  it("says nothing of old records when they are up to date", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    serve({ up_to_date: true });
    renderApp("/briefing");
    await screen.findByRole("region", { name: "Sales" });
    expect(screen.queryByText(/The records end on/)).toBeNull();
  });

  it("is read aloud as written, and asks first when it is about people", async () => {
    localStorage.setItem("nexora.read-aloud", "on");
    const speech = fakeSpeech([DEVICE_VOICE]);
    fakeBackend({ signedInAs: userWithRole("admin") });
    serve({ areas: ["sales", "hr"], figures: BRIEFING.figures.slice(0, 1) });
    const { user } = renderApp("/briefing");
    await user.click(await screen.findByRole("button", { name: "Read aloud" }));
    expect(speech.queue).toEqual([]);
    await user.click(screen.getByRole("button", { name: /Read it\?/ }));
    expect(speech.said()).toContain(
      "Revenue was 1.99 crore rupees, 23% more than in July 2018 (1.62 crore rupees).",
    );
    vi.unstubAllGlobals();
  });

  it("isn't offered to someone with no figures to see", async () => {
    const person = { ...userWithRole("hr"), permissions: ["knowledge:read"] };
    fakeBackend({ signedInAs: person });
    renderApp("/");
    await screen.findByRole("textbox", { name: "Ask NEXORA" });
    expect(screen.queryByRole("link", { name: /daily briefing/i })).toBeNull();
  });

  it("says when it can't be loaded", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    server.use(
      http.get("*/api/v1/insights/briefing", () => apiError(400, "bad_request", "No figures.")),
    );
    renderApp("/briefing");
    expect(await screen.findByText("The briefing didn’t load")).toBeVisible();
  });
});
