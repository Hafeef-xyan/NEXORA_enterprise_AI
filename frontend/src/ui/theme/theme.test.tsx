import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { THEME_STORAGE_KEY, readStoredPreference, resolveTheme } from "./theme";
import { ThemeProvider } from "./ThemeProvider";
import { ThemeSwitcher } from "./ThemeSwitcher";

describe("resolveTheme", () => {
  it("follows the system only for the system preference", () => {
    expect(resolveTheme("system", true)).toBe("dark");
    expect(resolveTheme("system", false)).toBe("light");
    expect(resolveTheme("light", true)).toBe("light");
    expect(resolveTheme("dark", false)).toBe("dark");
  });
});

describe("readStoredPreference", () => {
  it("ignores values it does not know", () => {
    localStorage.setItem(THEME_STORAGE_KEY, "sepia");
    expect(readStoredPreference()).toBe("system");
  });
});

describe("ThemeProvider", () => {
  it("applies the system theme by default", () => {
    window.__prefersDark = true;
    render(
      <ThemeProvider>
        <ThemeSwitcher />
      </ThemeProvider>,
    );

    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(screen.getByRole("radio", { name: "System" })).toBeChecked();
  });

  it("applies and remembers the chosen theme", async () => {
    render(
      <ThemeProvider>
        <ThemeSwitcher />
      </ThemeProvider>,
    );

    await userEvent.click(screen.getByRole("radio", { name: "Dark" }));

    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
  });

  it("keeps the selection when the chosen option is clicked again", async () => {
    render(
      <ThemeProvider>
        <ThemeSwitcher />
      </ThemeProvider>,
    );
    const light = screen.getByRole("radio", { name: "Light" });

    await userEvent.click(light);
    await userEvent.click(light);

    expect(light).toBeChecked();
    expect(document.documentElement.dataset.theme).toBe("light");
  });
});
