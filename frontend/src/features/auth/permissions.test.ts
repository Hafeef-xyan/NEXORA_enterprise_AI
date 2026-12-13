import { describe, expect, it } from "vitest";

import { roleSummary } from "./permissions";

describe("roleSummary", () => {
  it("shows the role and the department", () => {
    expect(roleSummary({ role: "admin", department: "IT Operations" })).toBe(
      "Administrator · IT Operations",
    );
  });

  it("drops a department that only repeats the role", () => {
    expect(roleSummary({ role: "fin", department: "Finance" })).toBe("Finance");
    expect(roleSummary({ role: "cs", department: "Customer Service" })).toBe("Customer service");
  });

  it("shows the role alone when there is no department", () => {
    expect(roleSummary({ role: "hr", department: null })).toBe("HR");
  });
});
