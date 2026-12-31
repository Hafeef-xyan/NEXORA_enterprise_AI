import AxeBuilder from "@axe-core/playwright";
import { test as base, expect, type Page } from "@playwright/test";

import { ADMIN, fakeApi, HR, PASSWORD, QUESTION, SELLER, type FakeApi } from "./fake-api";

/**
 * Smoke tests: the production build in a real browser, against the
 * fake API. Unlike the unit tests (jsdom), they see real layout and
 * real colours, so axe checks colour contrast here too.
 */

const test = base.extend<{
  signedOut: boolean;
  newcomer: boolean;
  as: "admin" | "hr" | "seller";
  api: FakeApi;
  csp: void;
}>({
  signedOut: [false, { option: true }],
  newcomer: [false, { option: true }],
  as: ["admin", { option: true }],
  api: [
    async ({ page, signedOut, newcomer, as }, use) => {
      const api = await fakeApi(page, {
        signedIn: !signedOut,
        newcomer,
        user: { admin: ADMIN, hr: HR, seller: SELLER }[as],
      });
      await use(api);
      expect(api.unexpected, "API calls the fake does not answer").toEqual([]);
    },
    { auto: true },
  ],
  // `vite preview` sends nginx's security headers (security-headers.conf):
  // anything the Content-Security-Policy blocks fails the test.
  csp: [
    async ({ page }, use) => {
      const violations: string[] = [];
      await page.exposeFunction("__reportCspViolation", (text: string) => violations.push(text));
      await page.addInitScript(() => {
        document.addEventListener("securitypolicyviolation", (event) => {
          const report = (window as unknown as { __reportCspViolation: (text: string) => void })
            .__reportCspViolation;
          report(`${event.effectiveDirective} blocked ${event.blockedURI || "inline"}`);
        });
      });
      await use();
      expect(violations, "Content-Security-Policy violations").toEqual([]);
    },
    { auto: true },
  ],
});

/** WCAG 2.2 level A and AA, as axe-core tests them. */
async function expectAccessible(page: Page) {
  // Colours part-way through a fade aren't the design's: let it finish.
  await page.evaluate(() =>
    Promise.allSettled(
      document
        .getAnimations()
        .filter((animation) => animation.effect?.getComputedTiming().endTime !== Infinity)
        .map((animation) => animation.finished),
    ).then(() => undefined),
  );
  const { violations } = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
    .analyze();
  expect(
    violations.map((violation) => ({
      rule: violation.id,
      where: violation.nodes.map((node) => node.target.join(" ")),
    })),
  ).toEqual([]);
}

const SCREENS = [
  ["/", "Assistant"],
  ["/briefing", "Daily briefing"],
  ["/alerts", "Alerts"],
  ["/insights", "Insights"],
  ["/documents", "Document search"],
  ["/account", "Account"],
  ["/admin/usage", "Usage"],
  ["/admin/users", "Users"],
  // The side panel, with the access editor.
  ["/admin/users?person=1", "Users"],
  ["/admin/audit", "Audit log"],
  ["/admin/feedback", "Feedback"],
  ["/admin/health", "System health"],
  ["/admin/data?table=customers", "Data browser"],
] as const;

async function open(page: Page, path: string) {
  await page.goto(path);
  await page.waitForLoadState("networkidle");
}

test.describe("on a first visit", () => {
  test.use({ newcomer: true });

  test("shows the newcomer around, once", async ({ page }) => {
    await open(page, "/");
    await expect(page.getByRole("dialog", { name: "Welcome to NEXORA" })).toBeVisible();
    await expectAccessible(page);
    for (let card = 1; card < 5; card++) await page.getByRole("button", { name: "Next" }).click();
    await page.getByRole("button", { name: "Start", exact: true }).click();
    await expect(page.getByRole("dialog")).toHaveCount(0);
    await page.reload();
    await expect(page.getByRole("textbox", { name: "Ask NEXORA" })).toBeVisible();
    await expect(page.getByRole("dialog")).toHaveCount(0);
  });
});

test.describe("signed out", () => {
  test.use({ signedOut: true });

  test("signs in and opens the page that was asked for", async ({ page }) => {
    await page.goto("/admin/usage");
    await expect(page).toHaveURL(/\/sign-in\?/);
    await expect(page.getByRole("heading", { level: 1, name: "Sign in" })).toBeVisible();
    await expectAccessible(page);

    await page.getByLabel("Username or email").fill(ADMIN.username);
    await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
    await page.getByRole("button", { name: "Sign in" }).click();

    await expect(page).toHaveURL("/admin/usage");
    await expect(page).toHaveTitle("Usage · NEXORA");
  });

  test("says so when the password is wrong", async ({ page }) => {
    await page.goto("/sign-in");
    await page.getByLabel("Username or email").fill(ADMIN.username);
    await page.getByLabel("Password", { exact: true }).fill("not-the-password");
    await page.getByRole("button", { name: "Sign in" }).click();

    await expect(page.getByRole("alert")).toBeVisible();
    await expect(page).toHaveURL(/\/sign-in/);
  });
});

test("streams a two-agent answer into a new conversation", async ({ page, api }) => {
  await open(page, "/");
  const composer = page.getByRole("textbox", { name: "Ask NEXORA" });
  await composer.fill(QUESTION);
  await composer.press("Enter");

  await expect(page).toHaveURL("/conversations/c-e2e");
  await expect(page.getByRole("heading", { level: 2, name: QUESTION })).toBeVisible();
  await expect(page.getByRole("cell", { name: "Kochi", exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: /Sales and Inventory · 21\.4 s/ })).toBeVisible();
  await expect(
    page.getByRole("navigation", { name: "Conversations" }).getByRole("link", { name: QUESTION }),
  ).toBeVisible();
  expect(api.asked).toEqual([QUESTION]);
  await expectAccessible(page);
});

for (const theme of ["light", "dark"] as const) {
  // A test each: together they come close to one test's time limit, as
  // the checks wait for Dottie to finish moving.
  for (const [path, title] of SCREENS) {
    test(`${path} opens and passes the WCAG AA checks, ${theme} theme`, async ({ page }) => {
      await page.addInitScript((value) => localStorage.setItem("nexora.theme", value), theme);
      await open(page, path);
      await expect(page).toHaveTitle(`${title} · NEXORA`);
      await expect(page.getByRole("alert"), "shows no error").toHaveCount(0);
      await expectAccessible(page);
    });
  }
}

test.describe("signed in as HR", () => {
  test.use({ as: "hr" });

  for (const theme of ["light", "dark"] as const) {
    test(`the Employees screen passes the WCAG AA checks and fits a phone, ${theme} theme`, async ({
      page,
    }) => {
      await page.addInitScript((value) => localStorage.setItem("nexora.theme", value), theme);
      for (const width of [1280, 375]) {
        await page.setViewportSize({ width, height: 812 });
        for (const path of [
          "/employees",
          "/employees?open=new",
          "/employees?open=1",
          "/employees?open=2",
        ]) {
          await open(page, path);
          await expect(page).toHaveTitle("Employees · NEXORA");
          await expect(page.getByRole("alert")).toHaveCount(0);
          await expectAccessible(page);
          const overflow = await page.evaluate(
            () => document.documentElement.scrollWidth - window.innerWidth,
          );
          expect(overflow, `${path} at ${width}px`).toBeLessThanOrEqual(0);
        }
      }
    });
  }
});

test.describe("signed in as a seller", () => {
  test.use({ as: "seller" });

  for (const theme of ["light", "dark"] as const) {
    test(`the Sales screen passes the WCAG AA checks and fits a phone, ${theme} theme`, async ({
      page,
    }) => {
      await page.addInitScript((value) => localStorage.setItem("nexora.theme", value), theme);
      for (const width of [1280, 375]) {
        await page.setViewportSize({ width, height: 812 });
        await open(page, "/sales");
        await expect(page).toHaveTitle("Sales · NEXORA");
        await expectAccessible(page);
        await page.getByRole("button", { name: "New sale" }).click();
        await page.getByLabel("Add a product").fill("aster");
        await expect(page.getByRole("button", { name: /Dock/ })).toBeDisabled();
        await expectAccessible(page);
        await page.getByRole("button", { name: /Laptop/ }).click();
        await page.getByRole("button", { name: "Record sale" }).click();
        await expect(page.getByText("Choose a customer.")).toBeVisible();
        await expectAccessible(page);

        await open(page, "/sales?open=7959");
        await expect(page.getByText("Part refunded").last()).toBeVisible();
        await expectAccessible(page);
        await page.getByRole("button", { name: "Cancel this sale" }).click();
        await expectAccessible(page);
        await page.getByRole("button", { name: "Keep it" }).click();
        await page.getByRole("button", { name: "Refund goods" }).click();
        await page.getByLabel(/returned$/).fill("1");
        await page.getByRole("button", { name: "Record refund" }).click();
        await expect(page.getByText("Say why, in a few words.")).toBeVisible();
        await expectAccessible(page);
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - window.innerWidth,
        );
        expect(overflow, `${width}px`).toBeLessThanOrEqual(0);
      }
    });
  }
});

test.describe("on a phone", () => {
  test.use({ viewport: { width: 375, height: 812 }, hasTouch: true, isMobile: true });

  test("navigates with the drawer, and no screen scrolls sideways", async ({ page }) => {
    await open(page, "/");
    await page.getByRole("button", { name: "Open navigation" }).click();
    const drawer = page.getByRole("dialog", { name: "Navigation" });
    await drawer.getByRole("link", { name: "Audit log" }).click();
    await expect(page).toHaveURL("/admin/audit");
    await expect(drawer).toBeHidden();

    for (const [path] of SCREENS) {
      await open(page, path);
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - window.innerWidth,
      );
      expect(overflow, `${path} is wider than the screen`).toBeLessThanOrEqual(0);
    }
  });
});

test("works from the keyboard: skip link, search palette, account menu", async ({ page }) => {
  // Not the home page: it focuses the question box, the one thing to do there.
  await open(page, "/admin/health");
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("main")).toBeFocused();

  await page.keyboard.press("Control+k");
  const palette = page.getByRole("dialog", { name: "Search NEXORA" });
  await expect(palette).toBeVisible();
  await page.keyboard.type("audit");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/admin/audit");
  await expect(palette).toBeHidden();

  await page.getByRole("button", { name: /account menu/i }).click();
  await page.getByRole("menuitem", { name: "Sign out" }).click();
  await expect(page).toHaveURL(/\/sign-in/);
  await expect(page.getByText("You’re signed out.")).toBeVisible();
});
