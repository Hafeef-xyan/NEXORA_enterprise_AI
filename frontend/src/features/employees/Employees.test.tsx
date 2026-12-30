import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { fakeBackend } from "@/test/fake-backend";
import { employee, fakeEmployees } from "@/test/fake-employees";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

const STAFF = [
  employee(),
  employee({
    id: 2,
    first_name: "Ravi",
    last_name: "Menon",
    email: "ravi@nexora.example",
    has_sign_in: false,
  }),
  employee({
    id: 3,
    first_name: "Leo",
    last_name: "Paul",
    email: "leo@nexora.example",
    status: "left",
    last_day: "2026-11-30",
    access_ended: true,
  }),
  employee({ id: 7, first_name: "Test", last_name: "Hr", email: "hr@x.test", is_self: true }),
];

async function openEmployees(path = "/employees", employees = STAFF) {
  fakeBackend({ signedInAs: userWithRole("hr") });
  const fake = fakeEmployees({ employees });
  const view = renderApp(path);
  await screen.findByRole("heading", { name: "Employees", level: 1, hidden: true });
  return { ...view, fake };
}

function rows() {
  return within(screen.getByRole("table", { name: "Employees, by name" }))
    .getAllByRole("row")
    .slice(1);
}

describe("the Employees screen", () => {
  it("lists people without showing salaries", async () => {
    const { container } = await openEmployees();
    await screen.findByRole("table", { name: "Employees, by name" });
    expect(rows()).toHaveLength(4);
    expect(rows()[2]).toHaveTextContent("Left");
    expect(container).not.toHaveTextContent("52,000");
    expect(await axeViolations(container)).toEqual([]);
  });

  it("is HR's alone", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    renderApp("/employees");
    expect(
      await screen.findByRole("heading", { name: "Employees isn’t available for your role" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Employees" })).not.toBeInTheDocument();
  });

  it("searches full names and filters by status", async () => {
    const { user, router } = await openEmployees();
    await screen.findByRole("table", { name: "Employees, by name" });
    await user.type(screen.getByRole("searchbox", { name: "Search" }), "ravi men");
    await waitFor(() => expect(rows()).toHaveLength(1));

    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    await user.selectOptions(screen.getByLabelText("Status"), "left");
    await waitFor(() => expect(rows()).toHaveLength(1));
    expect(rows()[0]).toHaveTextContent("Leo Paul");
    expect(router.state.location.search).toMatchObject({ status: "left" });
  });

  it("pages through a long list", async () => {
    const many = Array.from({ length: 60 }, (_, index) =>
      employee({ id: index + 1, email: `p${index}@x.test` }),
    );
    const { user } = await openEmployees("/employees", many);
    expect(await screen.findByText(/60 people · page 1 of 2/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(rows()).toHaveLength(10));
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
  });

  it("adds an employee after checking the form", async () => {
    const { user, fake } = await openEmployees();
    await user.click(await screen.findByRole("button", { name: "Add employee" }));
    const panel = await screen.findByRole("dialog", { name: "Add employee" });
    const form = within(panel);
    await user.type(await form.findByLabelText("First name"), "Zoe");
    await user.click(form.getByRole("button", { name: "Add employee" }));
    expect(form.getByText("Enter a last name.")).toBeInTheDocument();
    expect(form.getByText("Choose a department.")).toBeInTheDocument();
    expect(fake.calls.added).toEqual([]);
    expect(await axeViolations(panel)).toEqual([]);

    await user.type(form.getByLabelText("Last name"), "Das");
    await user.type(form.getByLabelText("Work email"), "ravi@nexora.example");
    await user.selectOptions(form.getByLabelText("Department"), "11");
    await user.type(form.getByLabelText("Monthly salary (₹)"), "45000.50");
    await user.click(form.getByRole("button", { name: "Add employee" }));
    expect(await form.findByText("Someone else already has this email.")).toBeInTheDocument();

    await user.clear(form.getByLabelText("Work email"));
    await user.type(form.getByLabelText("Work email"), "zoe@nexora.example");
    await user.click(form.getByRole("button", { name: "Add employee" }));
    expect(await screen.findByText("Zoe Das is added.")).toBeInTheDocument();
    expect(fake.calls.added.at(-1)).toEqual({
      first_name: "Zoe",
      last_name: "Das",
      email: "zoe@nexora.example",
      department_id: 11,
      hire_date: "2026-12-30",
      monthly_salary: 45000.5,
    });
    expect(await screen.findByRole("dialog", { name: "Zoe Das" })).toBeInTheDocument();
  });

  it("sends only what changed, and locks the email of someone who signs in", async () => {
    const { user, fake } = await openEmployees("/employees?open=1");
    const panel = within(await screen.findByRole("dialog", { name: "Asha Kumar" }));
    await user.click(await panel.findByRole("button", { name: "Edit" }));
    expect(panel.getByLabelText("Work email")).toBeDisabled();
    await user.clear(panel.getByLabelText("Monthly salary (₹)"));
    await user.type(panel.getByLabelText("Monthly salary (₹)"), "60000");
    await user.click(panel.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Saved Asha Kumar’s record.")).toBeInTheDocument();
    expect(fake.calls.edited).toEqual([{ monthly_salary: 60000 }]);
    expect(panel.getByText("₹60,000")).toBeInTheDocument();
  });

  it("records a last day, and can end access at once", async () => {
    const { user, fake } = await openEmployees("/employees?open=1");
    const panel = within(await screen.findByRole("dialog", { name: "Asha Kumar" }));
    await user.click(await panel.findByRole("button", { name: "Mark as leaving" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Is Asha Kumar leaving?" }));
    fireEvent.change(dialog.getByLabelText("Last working day"), {
      target: { value: "2027-01-15" },
    });
    await user.click(dialog.getByRole("checkbox"));
    await user.click(dialog.getByRole("button", { name: "Save last day" }));

    expect(await screen.findByText("Their NEXORA access has ended.")).toBeInTheDocument();
    expect(fake.calls.departures).toEqual([{ last_day: "2027-01-15", end_access_now: true }]);
    expect(await panel.findByText("They can’t use NEXORA any more.")).toBeInTheDocument();
  });

  it("says that a past day ends access now", async () => {
    const { user } = await openEmployees("/employees?open=1");
    const panel = within(await screen.findByRole("dialog", { name: "Asha Kumar" }));
    await user.click(await panel.findByRole("button", { name: "Mark as leaving" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Is Asha Kumar leaving?" }));
    fireEvent.change(dialog.getByLabelText("Last working day"), {
      target: { value: "2026-12-01" },
    });
    expect(dialog.getByText(/That day is over/)).toBeInTheDocument();
    expect(dialog.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it("brings someone back, and says who restores their access", async () => {
    const { user, fake } = await openEmployees("/employees?open=3");
    const panel = within(await screen.findByRole("dialog", { name: "Leo Paul" }));
    await user.click(await panel.findByRole("button", { name: "Bring back" }));
    expect(
      await screen.findByText("An administrator has to turn their sign-in back on."),
    ).toBeInTheDocument();
    expect(fake.calls.departures).toEqual([null]);
  });

  it("shows your own record without letting you change it", async () => {
    await openEmployees("/employees?open=7");
    const panel = within(await screen.findByRole("dialog", { name: "Test Hr" }));
    expect(await panel.findByText(/This is your own record/)).toBeInTheDocument();
    for (const name of ["Edit", "Mark as leaving"]) {
      expect(panel.queryByRole("button", { name })).not.toBeInTheDocument();
    }
  });
});
