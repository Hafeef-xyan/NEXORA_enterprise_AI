// The performance budget: run after `vite build` (npm run size).
//
// "First load" is everything the browser needs before the first screen
// can draw: the entry chunk, every chunk it imports statically, and
// their CSS. Screens loaded on demand are checked one by one. Sizes are
// gzip, which is what travels over the network (nginx gzips JS and CSS).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

// About 10% above the sizes when the budget was set (December 2026:
// 163.5 KB first-load JavaScript, 12.2 KB CSS, 48.9 KB largest chunk,
// the Markdown renderer). Raise a limit only on purpose, in review.
const BUDGET_KB = {
  firstLoadJs: 180,
  firstLoadCss: 14,
  lazyChunk: 55,
};

const dist = fileURLToPath(new URL("../dist/", import.meta.url));
const manifest = JSON.parse(readFileSync(join(dist, ".vite/manifest.json"), "utf8"));

const gzipKb = (file) => gzipSync(readFileSync(join(dist, file)), { level: 9 }).length / 1024;

const entryKey = Object.keys(manifest).find((key) => manifest[key].isEntry);
if (!entryKey) throw new Error("No entry chunk in the manifest: was the build run?");

/** The entry and every chunk it reaches by static import. */
const firstLoad = new Set();
(function walk(key) {
  if (firstLoad.has(key)) return;
  firstLoad.add(key);
  for (const next of manifest[key].imports ?? []) walk(next);
})(entryKey);

const rows = [];
const failures = [];
let jsTotal = 0;
let cssTotal = 0;
const cssSeen = new Set();
for (const key of firstLoad) {
  const chunk = manifest[key];
  const kb = gzipKb(chunk.file);
  jsTotal += kb;
  rows.push(["first load", chunk.file, kb]);
  for (const css of chunk.css ?? []) {
    if (cssSeen.has(css)) continue;
    cssSeen.add(css);
    const cssKb = gzipKb(css);
    cssTotal += cssKb;
    rows.push(["first load", css, cssKb]);
  }
}
for (const [key, chunk] of Object.entries(manifest)) {
  if (firstLoad.has(key) || !chunk.file.endsWith(".js")) continue;
  const kb = gzipKb(chunk.file);
  rows.push(["on demand", chunk.file, kb]);
  if (kb > BUDGET_KB.lazyChunk) {
    failures.push(
      `${chunk.file} is ${kb.toFixed(1)} KB, over the ${BUDGET_KB.lazyChunk} KB limit for one chunk`,
    );
  }
}
if (jsTotal > BUDGET_KB.firstLoadJs) {
  failures.push(
    `First-load JavaScript is ${jsTotal.toFixed(1)} KB, over the ${BUDGET_KB.firstLoadJs} KB budget`,
  );
}
if (cssTotal > BUDGET_KB.firstLoadCss) {
  failures.push(
    `First-load CSS is ${cssTotal.toFixed(1)} KB, over the ${BUDGET_KB.firstLoadCss} KB budget`,
  );
}

rows.sort((a, b) => a[0].localeCompare(b[0]) || b[2] - a[2]);
for (const [group, file, kb] of rows) {
  console.log(`${group.padEnd(11)} ${kb.toFixed(1).padStart(6)} KB  ${file}`);
}
console.log(
  `\nFirst load: ${jsTotal.toFixed(1)} KB JavaScript (budget ${BUDGET_KB.firstLoadJs}),` +
    ` ${cssTotal.toFixed(1)} KB CSS (budget ${BUDGET_KB.firstLoadCss}), gzip.`,
);
if (failures.length > 0) {
  console.error(`\nOver budget:\n- ${failures.join("\n- ")}`);
  process.exit(1);
}
console.log("Within budget.");
