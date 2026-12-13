import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { axeViolations } from "@/test/axe";
import { ThemeProvider, ToastProvider } from "@/ui";

import { KitPage } from "./KitPage";

function renderKit() {
  return render(
    <ThemeProvider>
      <ToastProvider>
        <KitPage />
      </ToastProvider>
    </ThemeProvider>,
  );
}

describe("KitPage", () => {
  it("has no accessibility violations", async () => {
    renderKit();
    expect(await axeViolations()).toEqual([]);
  });

  it("renders every section in both themes side by side", async () => {
    const { container } = renderKit();

    await userEvent.click(screen.getByRole("radio", { name: "Light and dark" }));

    expect(container.querySelector('[data-theme="light"]')).toBeInTheDocument();
    expect(container.querySelector('[data-theme="dark"]')).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { name: "Tables" })).toHaveLength(2);
    expect(await axeViolations()).toEqual([]);
  });
});
