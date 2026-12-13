import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";

import {
  ThemeContext,
  darkSchemeQuery,
  readStoredPreference,
  resolveTheme,
  storePreference,
  type ThemePreference,
} from "./theme";

/** Applies the chosen theme to <html data-theme> and follows the OS
 * setting while the preference is "system". */
export function ThemeProvider({ children }: { children: ReactNode }) {
  const [preference, setPreferenceState] = useState(readStoredPreference);
  const [systemIsDark, setSystemIsDark] = useState(() => darkSchemeQuery()?.matches ?? false);

  useEffect(() => {
    const query = darkSchemeQuery();
    if (!query) return;
    const onChange = (event: MediaQueryListEvent) => setSystemIsDark(event.matches);
    query.addEventListener("change", onChange);
    return () => query.removeEventListener("change", onChange);
  }, []);

  const resolved = resolveTheme(preference, systemIsDark);

  useEffect(() => {
    // Switch without animating every colour transition on the page:
    // transitions are off for the one frame the theme changes in.
    const root = document.documentElement;
    root.dataset.themeSwitching = "";
    root.dataset.theme = resolved;
    void getComputedStyle(root).color; // apply the new theme now
    const timer = setTimeout(() => delete root.dataset.themeSwitching, 0);
    return () => clearTimeout(timer);
  }, [resolved]);

  const setPreference = useCallback((next: ThemePreference) => {
    storePreference(next);
    setPreferenceState(next);
  }, []);

  const value = useMemo(
    () => ({ preference, resolved, setPreference }),
    [preference, resolved, setPreference],
  );

  return <ThemeContext value={value}>{children}</ThemeContext>;
}
