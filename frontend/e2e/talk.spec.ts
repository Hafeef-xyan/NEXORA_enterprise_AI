import { expect, test } from "@playwright/test";

import { fakeApi, SPOKEN } from "./fake-api";

/** Hold to talk with a (fake) microphone: the real recorder, under the
 * production headers, which must let this app and only it listen. */
test.use({
  permissions: ["microphone"],
  launchOptions: {
    args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
  },
});

test("a spoken question lands in the question box as plain WAV", async ({ page }) => {
  await fakeApi(page, { signedIn: true });
  await page.goto("/");
  const button = page.getByRole("button", { name: "Hold to talk" });
  await button.hover();
  const upload = page.waitForRequest("**/api/v1/speech/transcribe");
  await page.mouse.down();
  await expect(page.getByRole("button", { name: "Stop listening" })).toBeVisible();
  await page.waitForTimeout(1200);
  await page.mouse.up();

  const wav = (await upload).postDataBuffer()!;
  expect(wav.toString("latin1", 0, 4)).toBe("RIFF");
  expect(wav.readUInt32LE(24)).toBe(16_000);
  // About a second of samples, and not silence.
  expect(wav.length).toBeGreaterThan(16_000);
  expect(Math.max(...wav.subarray(44))).toBeGreaterThan(0);
  await expect(page.getByRole("textbox", { name: "Ask NEXORA" })).toHaveValue(SPOKEN);
});
