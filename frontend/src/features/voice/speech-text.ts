/**
 * An answer as it should be heard. It is taken from the answer on the
 * screen, so what is read is what is shown: no Markdown marks, and
 * nothing the page left out.
 */

/** Longer utterances make some voices stop early. */
const MAX_CHARS = 220;

const MONTHS = [
  "January",
  "February",
  "March",
  "April",
  "May",
  "June",
  "July",
  "August",
  "September",
  "October",
  "November",
  "December",
];

const UNITS: Record<string, string> = {
  L: "lakh",
  Cr: "crore",
  K: "thousand",
  k: "thousand",
  M: "million",
  B: "billion",
};

/** An amount in rupees: sign, figure and unit. A dash after a figure or
 * a word is not a minus. */
const RUPEES =
  /(?:(?<![\w)])([-−])\s?)?(?:₹|\bINR\b|\bRs\.?)\s?([-−]?)(\d+(?:\.\d+)?)(?:\s?(lakh crore|lakh|crore|thousand|million|billion|Cr|[LKkMB])\b)?/g;

/** Written forms that voices misread, as words. No figure changes. */
export function spoken(text: string): string {
  return (
    text
      // "[Source 1]", "(Sources 1, 3)": shown under the answer.
      .replace(/\s*[[(]\s*Sources?\s+\d+(?:(?:\s*,\s*|\s+and\s+)(?:Source\s+)?\d+)*\s*[\])]/gi, "")
      .replace(
        /\b(\d{4})-(\d{2})-(\d{2})\b/g,
        (whole, year: string, month: string, day: string) => {
          const name = MONTHS[Number(month) - 1];
          return name ? `${Number(day)} ${name} ${year}` : whole;
        },
      )
      // "12,34,567": some voices read each group as its own number.
      .replace(/\d{1,3}(?:,\d{2,3})*,\d{3}(?!\d)/g, (figure) => figure.replaceAll(",", ""))
      // "₹500-₹600" is a range, not a negative amount.
      .replace(/(?<=\d[\d.]*\s?[A-Za-z]*)\s?[-–—]\s?(?=(?:₹|INR\b|Rs\b)\s?\d)/g, " to ")
      .replace(
        RUPEES,
        (_, before: string | undefined, after: string, figure: string, unit?: string) =>
          `${before || after ? "minus " : ""}${figure}${unit ? ` ${UNITS[unit] ?? unit}` : ""} rupees`,
      )
      .replace(/\s+/g, " ")
      .replace(/\s+([.,;:!?])/g, "$1")
      .trim()
  );
}

const textOf = (node: Element) => spoken(node.textContent);

/** A row as "Kochi: Revenue 42.6 lakh rupees, Units in stock 1240". */
function tableRows(table: Element): string[] {
  const rows = [...table.querySelectorAll("tr")].map((row) => [...row.children].map(textOf));
  const [head = [], ...body] = rows;
  return body.map(([first = "", ...rest]) => {
    const cells = rest.flatMap((cell, index) =>
      cell ? [`${head[index + 1] ?? ""} ${cell}`.trim()] : [],
    );
    return cells.length > 0 ? `${first}: ${cells.join(", ")}` : first;
  });
}

/** The text blocks under an element, in reading order. */
function blocks(element: Element): string[] {
  return [...element.children].flatMap((child) => {
    if (child.matches("table")) return tableRows(child);
    if (child.matches("p, h1, h2, h3, h4, h5, h6, pre")) return [textOf(child)];
    if (child.matches("li") && !child.querySelector("p, ul, ol, table")) return [textOf(child)];
    if (child.matches("li") && child.querySelector(":scope > ul, :scope > ol")) {
      const own = [...child.childNodes]
        .filter((node) => !(node instanceof Element && node.matches("ul, ol")))
        .map((node) => node.textContent)
        .join("");
      const nested = [...child.querySelectorAll(":scope > ul, :scope > ol")].flatMap(blocks);
      return [spoken(own), ...nested];
    }
    return blocks(child);
  });
}

/** Cut at the end of a sentence, else after a comma, else at a space. */
function cut(text: string): string[] {
  const pieces: string[] = [];
  let rest = text;
  while (rest.length > MAX_CHARS) {
    const head = rest.slice(0, MAX_CHARS);
    const at =
      [/^.*[.!?;:](?=\s)/s, /^.*,(?=\s)/s, /^.*\s/s]
        .map((end) => end.exec(head)?.[0].length ?? 0)
        .find((length) => length > 0) ?? MAX_CHARS;
    pieces.push(rest.slice(0, at).trim());
    rest = rest.slice(at).trim();
  }
  return rest ? [...pieces, rest] : pieces;
}

/** What to say for an answer on the screen, in pieces a voice can take. */
export function speechFrom(answer: Element): string[] {
  return blocks(answer).filter(Boolean).flatMap(cut);
}
