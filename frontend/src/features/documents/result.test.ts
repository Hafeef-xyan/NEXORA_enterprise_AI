import { readableFolders } from "@/test/fake-backend";
import { userWithRole } from "@/test/fixtures";

import { folderAccess, folderLabel, searchExamples } from "./folders";
import { citesSources, groupSources, pagesLabel, toSearchResult } from "./result";

const page = (document_name: string, page_number: number | null, category = "hr") => ({
  document_name,
  source_path: `documents/${category}/${document_name}`,
  page_number,
  category,
  passages: [1],
});

it("puts the API's result in the screen's words", () => {
  const sources = [{ ...page("Leave_Policy.pdf", 2), passages: [1] }];
  expect(
    toSearchResult({
      query: "Leave days",
      answer: "24 days (Source 1).",
      retrieved_count: 2,
      grounding: { grounded: false, unknown_citations: [4], unsupported_numbers: ["30%"] },
      sources,
    }),
  ).toEqual({
    query: "Leave days",
    answer: "24 days (Source 1).",
    retrievedCount: 2,
    grounding: { grounded: false, unknownCitations: [4], unsupportedNumbers: ["30%"] },
    sources,
  });
});

describe("groupSources", () => {
  it("puts each document's pages and source numbers together, in the order the search ranked them", () => {
    const groups = groupSources([
      { ...page("Returns_SOP.pdf", 2, "sales"), passages: [1, 4] },
      { ...page("Refunds_SOP.pdf", 1, "sales"), passages: [2] },
      { ...page("Returns_SOP.pdf", 1, "sales"), passages: [3] },
    ]);

    expect(
      groups.map(({ title, pages, passages, category }) => ({ title, pages, passages, category })),
    ).toEqual([
      { title: "Returns SOP", pages: [1, 2], passages: [1, 3, 4], category: "sales" },
      { title: "Refunds SOP", pages: [1], passages: [2], category: "sales" },
    ]);
  });

  it("keeps a document whose pages are unknown", () => {
    expect(groupSources([page("Notes.txt", null)])[0]?.pages).toEqual([]);
  });
});

it("says which pages, in words", () => {
  expect(pagesLabel([])).toBe("");
  expect(pagesLabel([4])).toBe("Page 4");
  expect(pagesLabel([2, 5])).toBe("Pages 2 and 5");
  expect(pagesLabel([1, 3, 8])).toBe("Pages 1, 3 and 8");
});

describe("citesSources", () => {
  const sources = [page("Leave_Policy.pdf", 1)];

  it("counts a Source N citation", () => {
    expect(citesSources({ answer: "Employees get 24 days (source 2).", sources })).toBe(true);
  });

  it("counts a source document named in the answer, with or without underscores", () => {
    expect(citesSources({ answer: "Per the Leave Policy, page 1: 24 days.", sources })).toBe(true);
    expect(citesSources({ answer: "See Leave_Policy.pdf.", sources })).toBe(true);
  });

  it("does not count an answer that names nothing it was given", () => {
    expect(
      citesSources({
        answer: "The information is not available in the documents you can access.",
        sources,
      }),
    ).toBe(false);
  });
});

describe("folders", () => {
  it("covers the company-wide folders for HR and leaves the department ones out", () => {
    const { readable, withheld } = folderAccess(readableFolders(userWithRole("hr").permissions));
    expect(readable.map((folder) => folder.label)).toEqual([
      "Company",
      "Employee handbook",
      "HR",
      "IT",
    ]);
    expect(withheld.map((folder) => folder.label)).toEqual([
      "Finance",
      "Sales",
      "Inventory",
      "Procurement",
    ]);
  });

  it("adds a department's procedures for those who read its data", () => {
    const { readable, withheld } = folderAccess(readableFolders(userWithRole("sales").permissions));
    expect(readable.map((folder) => folder.id)).toEqual([
      "company",
      "employee_handbook",
      "hr",
      "it",
      "sales",
      "inventory",
    ]);
    expect(withheld.map((folder) => folder.id)).toEqual(["finance", "procurement"]);
    expect(folderAccess(readableFolders(userWithRole("admin").permissions)).withheld).toEqual([]);
  });

  it("offers questions from the person's own folders, departments first", () => {
    expect(searchExamples(readableFolders(userWithRole("hr").permissions))).toEqual([
      "How many remote-working days can employees request per week?",
      "Within how many working days must expense claims be submitted?",
      "How many days of annual leave do employees get?",
      "What should employees avoid when choosing a password?",
    ]);
    expect(searchExamples(readableFolders(userWithRole("sales").permissions)).slice(0, 2)).toEqual([
      "What is the procedure for customer refunds?",
      "What should staff do when goods arrive damaged?",
    ]);
    expect(searchExamples([])).toEqual([]);
  });

  it("names folders as people call them, including ones added later", () => {
    expect(folderLabel("employee_handbook")).toBe("Employee handbook");
    expect(folderLabel("HR")).toBe("HR");
    expect(folderLabel("legal_contracts")).toBe("Legal contracts");
  });
});
