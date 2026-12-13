import { safeRedirect } from "./redirect";

describe("safeRedirect", () => {
  it.each([
    ["/account", "/account"],
    ["/admin/audit?user=7#row-3", "/admin/audit?user=7#row-3"],
  ])("keeps the app page %s", (target, expected) => {
    expect(safeRedirect(target)).toBe(expected);
  });

  it.each([
    [undefined],
    [""],
    ["https://evil.example"],
    ["//evil.example"],
    ["/\\evil.example"],
    ["/\t/evil.example"],
    ["javascript:alert(1)"],
    ["/sign-in"],
    ["/sign-in?redirect=/account"],
  ])("sends %j home instead", (target) => {
    expect(safeRedirect(target)).toBe("/");
  });
});
