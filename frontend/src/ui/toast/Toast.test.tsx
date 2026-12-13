import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { ToastProvider } from "./ToastProvider";
import { useToast } from "./useToast";

function SaveButton() {
  const toast = useToast();
  return (
    <button type="button" onClick={() => toast({ tone: "good", title: "Rating saved" })}>
      Save
    </button>
  );
}

describe("toasts", () => {
  it("shows a message and can be dismissed", async () => {
    render(
      <ToastProvider>
        <SaveButton />
      </ToastProvider>,
    );

    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    // Radix renders the toast and an announcement for screen readers.
    expect((await screen.findAllByText("Rating saved")).length).toBeGreaterThan(0);

    await userEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    await vi.waitFor(() => expect(screen.queryByRole("button", { name: "Dismiss" })).toBeNull());
  });

  it("needs its provider", () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    expect(() => render(<SaveButton />)).toThrow(/ToastProvider/);
  });
});
