import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { Button } from "./Button";
import { Dialog, DialogClose, DialogContent, DialogTrigger, DrawerContent } from "./Dialog";

function ConfirmDelete() {
  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button>Delete conversation</Button>
      </DialogTrigger>
      <DialogContent
        title="Delete this conversation?"
        description="This cannot be undone."
        footer={
          <DialogClose asChild>
            <Button>Keep it</Button>
          </DialogClose>
        }
      />
    </Dialog>
  );
}

describe("DialogContent", () => {
  it("opens as a named, described modal dialog", async () => {
    render(<ConfirmDelete />);
    await userEvent.click(screen.getByRole("button", { name: "Delete conversation" }));

    const dialog = screen.getByRole("dialog", { name: "Delete this conversation?" });
    expect(dialog).toHaveAccessibleDescription("This cannot be undone.");
  });

  it("closes on Escape and returns focus to the trigger", async () => {
    render(<ConfirmDelete />);
    const trigger = screen.getByRole("button", { name: "Delete conversation" });
    await userEvent.click(trigger);

    await userEvent.keyboard("{Escape}");

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("closes from its own close button", async () => {
    render(<ConfirmDelete />);
    await userEvent.click(screen.getByRole("button", { name: "Delete conversation" }));

    await userEvent.click(screen.getByRole("button", { name: "Close" }));

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("DrawerContent", () => {
  it("shows details as a dialog without requiring a description", async () => {
    const error = vi.spyOn(console, "error");
    const warn = vi.spyOn(console, "warn");
    render(
      <Dialog>
        <DialogTrigger asChild>
          <Button>Open event</Button>
        </DialogTrigger>
        <DrawerContent title="Audit event">
          <p>Details</p>
        </DrawerContent>
      </Dialog>,
    );

    await userEvent.click(screen.getByRole("button", { name: "Open event" }));

    expect(screen.getByRole("dialog", { name: "Audit event" })).toHaveTextContent("Details");
    expect(error).not.toHaveBeenCalled();
    expect(warn).not.toHaveBeenCalled();
  });
});
