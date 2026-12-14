import { parseSignInSearch } from "./sign-in-search";

describe("parseSignInSearch", () => {
  it("keeps a redirect and a known reason", () => {
    expect(parseSignInSearch({ redirect: "/admin/audit", reason: "session-ended" })).toEqual({
      redirect: "/admin/audit",
      reason: "session-ended",
    });
  });

  it("drops values of the wrong type or unknown reasons", () => {
    expect(parseSignInSearch({ redirect: 42, reason: "hacked" })).toEqual({});
    expect(parseSignInSearch({ redirect: ["/a"], reason: null })).toEqual({});
  });

  it("ignores other parameters", () => {
    expect(parseSignInSearch({ reason: "signed-out", extra: "x" })).toEqual({
      reason: "signed-out",
    });
  });

  it("accepts anything that is not an object", () => {
    expect(parseSignInSearch(undefined)).toEqual({});
    expect(parseSignInSearch("redirect=/")).toEqual({});
  });
});
