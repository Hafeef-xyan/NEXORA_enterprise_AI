import { BRANCHES, KOCHI } from "@/test/fixtures";

import { branchName, branchSummary, isLimited, levelSummary } from "./branch-scope";

const KOZHIKODE = BRANCHES[1]!;

const regional = {
  level: "regional_manager",
  level_label: "Regional Manager",
  all_branches: false,
  branches: [KOCHI, KOZHIKODE],
  region: "Kerala",
};

describe("branch scope wording", () => {
  it("names the region beside the level", () => {
    expect(levelSummary(regional)).toBe("Regional Manager · Kerala");
    expect(levelSummary({ ...regional, region: null })).toBe("Regional Manager");
  });

  it("lists limited branches and says so", () => {
    expect(branchSummary(regional)).toBe("Kochi Main Branch and Kozhikode Branch");
    expect(isLimited(regional)).toBe(true);
  });

  it("says every branch, not a list of six", () => {
    const all = { ...regional, all_branches: true, branches: BRANCHES, region: null };
    expect(branchSummary(all)).toBe("every branch");
    expect(isLimited(all)).toBe(false);
  });

  it("says no branch when none is assigned", () => {
    expect(branchSummary({ ...regional, branches: [] })).toBe("no branch");
  });

  it("names the home branch only when the access lists it", () => {
    expect(branchName(regional, 2)).toBe("Kozhikode Branch");
    expect(branchName(regional, 6)).toBeNull();
    expect(branchName(regional, null)).toBeNull();
  });
});
