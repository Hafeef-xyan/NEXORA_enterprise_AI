import { sourceNumbersLabel, uniqueSources } from "./format";

const page = (page_number: number, passages: number[]) => ({
  document_name: "Leave_Policy.pdf",
  source_path: "hr/Leave_Policy.pdf",
  page_number,
  category: "hr",
  passages,
});

it("says how an answer cites a source", () => {
  expect(sourceNumbersLabel([])).toBe("");
  expect(sourceNumbersLabel(undefined)).toBe("");
  expect(sourceNumbersLabel([2])).toBe("Source 2");
  expect(sourceNumbersLabel([3, 1])).toBe("Sources 1 and 3");
  expect(sourceNumbersLabel([4, 1, 3, 1])).toBe("Sources 1, 3 and 4");
});

it("lists each page once, with every source number that points to it", () => {
  expect(uniqueSources([page(2, [1]), page(5, [2]), page(2, [3])])).toEqual([
    page(2, [1, 3]),
    page(5, [2]),
  ]);
});

it("reads a streamed source without source numbers as having none", () => {
  const { passages, ...older } = page(2, []);
  expect(passages).toEqual([]);
  expect(uniqueSources([older as ReturnType<typeof page>])).toEqual([page(2, [])]);
});
