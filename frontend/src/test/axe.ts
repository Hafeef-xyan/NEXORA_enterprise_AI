import axe from "axe-core";

/**
 * Accessibility check with axe-core. Colour contrast is off because
 * jsdom cannot compute styles; contrast is checked on the tokens
 * themselves (see the note in src/styles/tokens.css).
 */
export async function axeViolations(container: Element = document.body) {
  const results = await axe.run(container, {
    rules: { "color-contrast": { enabled: false } },
  });
  return results.violations.map(
    (v) => `${v.id}: ${v.help} (${v.nodes.map((n) => n.target.join(" ")).join(", ")})`,
  );
}
