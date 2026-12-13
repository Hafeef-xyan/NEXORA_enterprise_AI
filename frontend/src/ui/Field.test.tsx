import { render, screen } from "@testing-library/react";

import { Field } from "./Field";
import { Input, Textarea } from "./Input";

describe("Field", () => {
  it("labels its control and describes it with the hint", () => {
    render(
      <Field label="New password" hint="At least 12 characters.">
        <Input type="password" />
      </Field>,
    );

    const input = screen.getByLabelText("New password");
    expect(input).toHaveAccessibleDescription("At least 12 characters.");
    expect(input).not.toHaveAttribute("aria-invalid");
  });

  it("marks the control invalid and reads the error with it", () => {
    render(
      <Field label="Password" hint="Case-sensitive." error="Incorrect username or password.">
        <Input type="password" />
      </Field>,
    );

    const input = screen.getByLabelText("Password");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveAccessibleDescription("Case-sensitive. Incorrect username or password.");
  });

  it("works with a textarea", () => {
    render(
      <Field label="Comment" aside="Optional">
        <Textarea />
      </Field>,
    );
    expect(screen.getByLabelText("Comment").tagName).toBe("TEXTAREA");
  });
});
