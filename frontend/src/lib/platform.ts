/** Apple keyboards use ⌘ where others use Ctrl. */
export const IS_APPLE =
  typeof navigator !== "undefined" && /Mac|iPhone|iPad|iPod/.test(navigator.userAgent);

/** The shortcut modifier as printed on the key. */
export const MOD_KEY = IS_APPLE ? "⌘" : "Ctrl";

/** For aria-keyshortcuts. */
export const MOD_KEY_ARIA = IS_APPLE ? "Meta" : "Control";
