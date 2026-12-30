import { Trash } from "lucide-react";
import { useId, useState, type ReactNode } from "react";

import { toApiError } from "@/lib/api/errors";
import { Button, Field, IconButton, Input, Notice, SegmentedControl, Select } from "@/ui";

import { Finder } from "./Finder";
import {
  PAYMENT_LABELS,
  formatDay,
  lineError,
  linePaise,
  movesTheCalendar,
  rupees,
  useCustomerSearch,
  useProductSearch,
  useRecordSale,
  type Line,
  type PaymentMethod,
  type Sale,
  type SaleCustomer,
  type SaleOptions,
  type SaleProduct,
} from "./sales";

const NEW_CUSTOMER = { name: "", phone: "", email: "", address: "" };

export function SaleForm({
  options,
  onRecorded,
  onCancel,
}: {
  options: SaleOptions;
  onRecorded: (sale: Sale) => void;
  onCancel: () => void;
}) {
  // One id for this sale however often it is sent, so a lost reply and a
  // second try can't record it twice.
  const [requestId] = useState(() => crypto.randomUUID());
  const [branchId, setBranchId] = useState(options.branches[0]!.id);
  const [customerKind, setCustomerKind] = useState<"existing" | "new">("existing");
  const [customer, setCustomer] = useState<SaleCustomer | null>(null);
  const [newCustomer, setNewCustomer] = useState(NEW_CUSTOMER);
  const [lines, setLines] = useState<Line[]>([]);
  const [day, setDay] = useState(options.today);
  const [payment, setPayment] = useState<PaymentMethod | "" | "later">("");
  const [checked, setChecked] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const record = useRecordSale();

  const total = lines.reduce((sum, line) => sum + linePaise(line), 0) / 100;
  const dateWrong = !day || day > options.today || day < options.earliest_date;
  const errors = {
    customer: customerKind === "existing" && !customer ? "Choose a customer." : null,
    products: lines.length === 0 ? "Add at least one product." : null,
    day: dateWrong
      ? `Choose a day from ${formatDay(options.earliest_date)} to ${formatDay(options.today)}.`
      : null,
    payment: payment === "" ? "Choose how they pay." : null,
  };
  const newCustomerWrong =
    customerKind === "new" && Object.values(newCustomer).some((value) => !value.trim());
  const ready =
    Object.values(errors).every((error) => error === null) &&
    !newCustomerWrong &&
    lines.every((line) => !lineError(line, options.max_discount_percent));

  function changeLine(id: number, change: Partial<Line>) {
    setLines(lines.map((line) => (line.product.id === id ? { ...line, ...change } : line)));
  }

  async function save() {
    setChecked(true);
    setFailure(null);
    if (!ready || payment === "") return;
    try {
      const sale = await record.mutateAsync({
        request_id: requestId,
        branch_id: branchId,
        ...(customerKind === "new" ? { new_customer: newCustomer } : { customer_id: customer!.id }),
        items: lines.map((line) => ({
          product_id: line.product.id,
          quantity: Number(line.quantity),
          discount_percent: Number(line.discount) || 0,
        })),
        sale_date: day,
        payment_method: payment === "later" ? null : payment,
        expected_total: total,
      });
      onRecorded(sale);
    } catch (error) {
      setFailure(toApiError(error).message);
    }
  }

  return (
    <form
      noValidate
      className="flex flex-col"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <Section title="Where and when">
        <div className="grid gap-5 sm:grid-cols-2">
          <Field label="Branch">
            <Select
              value={branchId}
              onChange={(event) => {
                // Stock belongs to a branch, so its products start again.
                setBranchId(Number(event.target.value));
                setLines([]);
              }}
            >
              {options.branches.map((branch) => (
                <option key={branch.id} value={branch.id}>
                  {branch.name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Sale date" error={checked ? errors.day : null}>
            <Input
              type="date"
              min={options.earliest_date}
              max={options.today}
              value={day}
              onChange={(event) => setDay(event.target.value)}
            />
          </Field>
        </div>
        {!dateWrong && movesTheCalendar(day, options.latest_sale) && (
          <Notice tone="attention" title="This is long after the last sale" className="mt-4">
            The last sale is from {formatDay(options.latest_sale!)}. The daily briefing and alerts
            follow the newest sale, so for everyone they will move to {formatDay(day)}.
          </Notice>
        )}
      </Section>

      <Section title="Customer">
        <SegmentedControl
          className="mb-4"
          label="Customer"
          value={customerKind}
          onChange={setCustomerKind}
          options={[
            { value: "existing", label: "Existing" },
            { value: "new", label: "New" },
          ]}
        />
        {customerKind === "new" ? (
          <div className="grid gap-5 sm:grid-cols-2">
            {(
              [
                ["name", "Name", 120, "text"],
                ["phone", "Phone", 24, "tel"],
                ["email", "Email", 120, "email"],
                ["address", "Address", 36, "text"],
              ] as const
            ).map(([key, label, maxLength, type]) => (
              <Field
                key={key}
                label={label}
                error={checked && !newCustomer[key].trim() ? `Enter their ${key}.` : null}
              >
                <Input
                  type={type}
                  autoComplete="off"
                  maxLength={maxLength}
                  value={newCustomer[key]}
                  onChange={(event) =>
                    setNewCustomer({ ...newCustomer, [key]: event.target.value })
                  }
                />
              </Field>
            ))}
          </div>
        ) : customer ? (
          <div className="flex items-center justify-between gap-3">
            <div className="min-w-0">
              <p className="truncate text-ui font-medium text-ink">{customer.name}</p>
              <p className="truncate text-label text-ink-3">
                {customer.phone} · {customer.email}
              </p>
            </div>
            <Button size="sm" onClick={() => setCustomer(null)}>
              Change customer
            </Button>
          </div>
        ) : (
          <CustomerFinder error={checked ? errors.customer : null} onPick={setCustomer} />
        )}
      </Section>

      <Section title="Products">
        {lines.length > 0 && (
          <ul className="mb-5 divide-y divide-rule border-y border-rule">
            {lines.map((line) => (
              <LineRow
                key={line.product.id}
                line={line}
                maxDiscount={options.max_discount_percent}
                onChange={(change) => changeLine(line.product.id, change)}
                onRemove={() =>
                  setLines(lines.filter((other) => other.product.id !== line.product.id))
                }
              />
            ))}
          </ul>
        )}
        <ProductFinder
          key={branchId}
          branchId={branchId}
          chosen={lines.map((line) => line.product.id)}
          error={checked ? errors.products : null}
          onPick={(product) => setLines([...lines, { product, quantity: "1", discount: "" }])}
        />
      </Section>

      <Section title="Payment">
        <Field label="How they pay" error={checked ? errors.payment : null}>
          <Select
            value={payment}
            onChange={(event) => setPayment(event.target.value as PaymentMethod | "" | "later")}
          >
            <option value="">Choose one</option>
            <optgroup label="Paid now">
              {Object.entries(PAYMENT_LABELS).map(([method, label]) => (
                <option key={method} value={method}>
                  {label}
                </option>
              ))}
            </optgroup>
            <option value="later">Later: invoice due in 30 days</option>
          </Select>
        </Field>
        <p className="mt-6 flex items-baseline justify-between gap-4" aria-live="polite">
          <span className="text-ui text-ink-2">Total</span>
          <span className="text-title font-semibold tabular-nums text-ink">{rupees(total)}</span>
        </p>
      </Section>

      {failure && (
        <Notice tone="trouble" className="mb-4">
          {failure}
        </Notice>
      )}
      {checked && !ready && (
        <Notice tone="attention" className="mb-4">
          Some details are missing or need a change. They’re marked above.
        </Notice>
      )}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" loading={record.isPending}>
          Record sale
        </Button>
        <Button onClick={onCancel}>Cancel</Button>
      </div>
    </form>
  );
}

function CustomerFinder({
  error,
  onPick,
}: {
  error: string | null;
  onPick: (customer: SaleCustomer) => void;
}) {
  const [query, setQuery] = useState("");
  return (
    <Finder
      label="Find a customer"
      placeholder="Name, phone or email"
      query={query}
      onQueryChange={setQuery}
      results={useCustomerSearch(query.trim())}
      empty="No customer found. You can add a new one."
      error={error}
      describe={(found) => ({ title: found.name, detail: `${found.phone} · ${found.email}` })}
      onPick={onPick}
    />
  );
}

function ProductFinder({
  branchId,
  chosen,
  error,
  onPick,
}: {
  branchId: number;
  chosen: number[];
  error: string | null;
  onPick: (product: SaleProduct) => void;
}) {
  const [query, setQuery] = useState("");
  return (
    <Finder
      label="Add a product"
      placeholder="Name or SKU"
      query={query}
      onQueryChange={setQuery}
      results={useProductSearch(branchId, query.trim())}
      empty="No product found."
      error={error}
      disabled={(product) => product.in_stock === 0 || chosen.includes(product.id)}
      describe={(product) => ({
        title: product.name,
        detail: `${rupees(product.price)} · ${
          chosen.includes(product.id)
            ? "already added"
            : product.in_stock === 0
              ? "out of stock"
              : `${product.in_stock} in stock`
        }`,
      })}
      onPick={onPick}
    />
  );
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="mb-6 border-b border-rule pb-6">
      <h3 id={id} className="mb-4 text-lead font-semibold text-ink">
        {title}
      </h3>
      {children}
    </section>
  );
}

function LineRow({
  line,
  maxDiscount,
  onChange,
  onRemove,
}: {
  line: Line;
  maxDiscount: number;
  onChange: (change: Partial<Line>) => void;
  onRemove: () => void;
}) {
  const { product } = line;
  const error = lineError(line, maxDiscount);
  return (
    <li className="py-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-ui font-medium text-ink">{product.name}</p>
          <p className="text-label text-ink-3">
            {rupees(product.price)} each · {product.in_stock} in stock
          </p>
        </div>
        <IconButton
          label={`Remove ${product.name}`}
          icon={<Trash aria-hidden="true" className="size-4" />}
          onClick={onRemove}
        />
      </div>
      <div className="mt-3 flex flex-wrap items-end gap-3">
        <Field label="Quantity" className="w-24">
          <Input
            inputMode="numeric"
            autoComplete="off"
            aria-label={`Quantity of ${product.name}`}
            value={line.quantity}
            onChange={(event) => onChange({ quantity: event.target.value.trim() })}
          />
        </Field>
        <Field label="Discount %" className="w-24">
          <Input
            inputMode="decimal"
            autoComplete="off"
            placeholder="0"
            aria-label={`Discount on ${product.name}, percent`}
            value={line.discount}
            onChange={(event) => onChange({ discount: event.target.value.trim() })}
          />
        </Field>
        <p className="ml-auto pb-2 text-ui font-medium tabular-nums text-ink">
          {error ? "–" : rupees(linePaise(line) / 100)}
        </p>
      </div>
      {error && (
        <p role="alert" className="mt-2 text-label text-trouble">
          {error}
        </p>
      )}
    </li>
  );
}
