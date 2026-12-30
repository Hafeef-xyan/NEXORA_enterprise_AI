import { fireEvent, screen, within } from "@testing-library/react";

import { axeViolations } from "@/test/axe";
import { fakeBackend } from "@/test/fake-backend";
import { fakeSales, sale } from "@/test/fake-sales";
import { userWithRole } from "@/test/fixtures";
import { renderApp } from "@/test/render-app";

import { lineError, linePaise, type Line } from "./sales";

async function openForm(options: Parameters<typeof fakeSales>[0] = {}) {
  fakeBackend({ signedInAs: userWithRole("sales") });
  const fake = fakeSales(options);
  const { user } = renderApp("/sales?open=new");
  const panel = await screen.findByRole("dialog", { name: "New sale" });
  const form = within(panel);
  await form.findByLabelText("Branch");
  async function pick(box: string, query: string, result: RegExp) {
    await user.type(form.getByLabelText(box), query);
    await user.click(await form.findByRole("button", { name: result }));
  }
  return { user, fake, panel, form, pick };
}

function line(price: number, quantity: string, discount = ""): Line {
  return {
    product: { id: 1, name: "P", sku: "S", price, in_stock: 5 },
    quantity,
    discount,
  };
}

describe("the money on a line", () => {
  it.each([
    [line(999.99, "3"), 299997],
    [line(999.99, "1", "7.5"), 92499],
    // Half a paisa of discount rounds up, as on the server.
    [line(0.1, "1", "5"), 9],
    [line(72952, "2", "10"), 13131360],
  ])("is exact to the paisa", (item, paise) => {
    expect(linePaise(item)).toBe(paise);
  });

  it("refuses more than the stock or the discount limit", () => {
    expect(lineError(line(10, "5", "10"), 10)).toBeNull();
    expect(lineError(line(10, "6"), 10)).toBe("Only 5 in stock.");
    expect(lineError(line(10, "1.5"), 10)).toBe("Enter a whole quantity.");
    expect(lineError(line(10, "0"), 10)).toBe("Enter a whole quantity.");
    expect(lineError(line(10, "1", "10.01"), 10)).toMatch(/0 to 10%/);
  });
});

describe("the Sales screen", () => {
  it("lists what was recorded, and who has to pay", async () => {
    fakeBackend({ signedInAs: userWithRole("sales") });
    fakeSales({ sales: [sale(), sale({ order_id: 7958, invoice_status: "pending" })] });
    const { container } = renderApp("/sales");

    const table = await screen.findByRole("table", { name: /Sales recorded in NEXORA/ });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("Paid");
    expect(rows[1]).toHaveTextContent(/Due .*2027/);
    expect(await axeViolations(container)).toEqual([]);
  });

  it("is for the sales team only", async () => {
    fakeBackend({ signedInAs: userWithRole("admin") });
    renderApp("/sales");
    expect(
      await screen.findByRole("heading", { name: "Sales isn’t available for your role" }),
    ).toBeInTheDocument();
  });

  it("records a sale with a discount", async () => {
    const { user, fake, panel, form, pick } = await openForm();
    await pick("Find a customer", "arjun", /Arjun Menon/);
    await pick("Add a product", "mouse", /Aster Mouse/);
    await user.clear(form.getByLabelText("Quantity of Aster Mouse"));
    await user.type(form.getByLabelText("Quantity of Aster Mouse"), "2");
    await user.type(form.getByLabelText("Discount on Aster Mouse, percent"), "5");
    await user.selectOptions(form.getByLabelText("How they pay"), "UPI");
    expect(await axeViolations(panel)).toEqual([]);
    await user.click(form.getByRole("button", { name: "Record sale" }));

    expect(await screen.findByText("Order 7959 is recorded.")).toBeInTheDocument();
    expect(fake.calls.recorded).toEqual([
      {
        request_id: expect.any(String),
        branch_id: 1,
        customer_id: 1,
        items: [{ product_id: 2, quantity: 2, discount_percent: 5 }],
        sale_date: "2026-12-30",
        payment_method: "UPI",
        expected_total: 1899.98,
      },
    ]);
    expect(await screen.findByRole("table")).toHaveTextContent("Arjun Menon");
  });

  it("sends nothing until the form is complete", async () => {
    const { user, fake, form } = await openForm();
    await user.click(form.getByRole("button", { name: "Record sale" }));
    for (const message of [
      "Choose a customer.",
      "Add at least one product.",
      "Choose how they pay.",
    ]) {
      expect(form.getByText(message)).toBeInTheDocument();
    }
    expect(fake.calls.recorded).toEqual([]);
  });

  it("won't add a product that is out of stock", async () => {
    const { user, form } = await openForm();
    await user.type(form.getByLabelText("Add a product"), "dock");
    expect(await form.findByRole("button", { name: /Aster Dock/ })).toBeDisabled();
  });

  it("takes a new customer who pays later", async () => {
    const { user, fake, form, pick } = await openForm();
    await user.click(form.getByRole("radio", { name: "New" }));
    await user.type(form.getByLabelText("Name"), "Meera Das");
    await user.type(form.getByLabelText("Phone"), "9876543210");
    await user.type(form.getByLabelText("Email"), "meera@example.com");
    await user.type(form.getByLabelText("Address"), "1, Beach Road");
    await pick("Add a product", "laptop", /AsterBook/);
    await user.selectOptions(form.getByLabelText("How they pay"), "later");
    await user.click(form.getByRole("button", { name: "Record sale" }));

    expect(await screen.findByText("Order 7959 is recorded.")).toBeInTheDocument();
    expect(fake.calls.recorded[0]).toMatchObject({
      new_customer: { name: "Meera Das" },
      payment_method: null,
    });
    expect(fake.calls.recorded[0]).not.toHaveProperty("customer_id");
  });

  it("keeps the sale's id when it has to be sent again", async () => {
    const { user, fake, form, pick } = await openForm({
      refuse: "Not enough stock of Aster Mouse: this branch has 0.",
    });
    await pick("Find a customer", "arjun", /Arjun Menon/);
    await pick("Add a product", "mouse", /Aster Mouse/);
    await user.selectOptions(form.getByLabelText("How they pay"), "cash");
    await user.click(form.getByRole("button", { name: "Record sale" }));
    expect(await form.findByText(/Not enough stock/)).toBeInTheDocument();
    await user.click(form.getByRole("button", { name: "Record sale" }));
    await screen.findByText("Order 7959 is recorded.");
    expect(fake.calls.recorded[0]!.request_id).toBe(fake.calls.recorded[1]!.request_id);
  });

  it("warns before a sale moves the briefing past a gap in the data", async () => {
    const { form } = await openForm({ latest: "2018-08-31" });
    expect(form.getByText(/for everyone they will move to/)).toBeInTheDocument();
    fireEvent.change(form.getByLabelText("Sale date"), { target: { value: "2018-09-01" } });
    expect(form.queryByText(/for everyone they will move to/)).not.toBeInTheDocument();
  });
});
