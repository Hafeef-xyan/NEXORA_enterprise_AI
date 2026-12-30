import { useState } from "react";

import { toApiError } from "@/lib/api/errors";
import { Button, Field, Input, Notice } from "@/ui";

import { paymentLabel, refundPaise, rupees, useRefundSale, type SaleDetail } from "./sales";

export function RefundForm({
  detail,
  onRefunded,
  onCancel,
}: {
  detail: SaleDetail;
  onRefunded: (amount: number) => void;
  onCancel: () => void;
}) {
  // One id for this refund however often it is sent, so a lost reply and
  // a second try can't refund twice.
  const [requestId] = useState(() => crypto.randomUUID());
  const [quantities, setQuantities] = useState<Record<number, string>>({});
  const [restock, setRestock] = useState(true);
  const [reason, setReason] = useState("");
  const [checked, setChecked] = useState(false);
  const [failure, setFailure] = useState<string | null>(null);
  const refund = useRefundSale();

  const lines = detail.items
    .map((item) => ({ item, left: item.quantity - item.returned }))
    .filter((line) => line.left > 0)
    .map((line) => {
      const typed = quantities[line.item.product_id] ?? "";
      const quantity = typed === "" ? 0 : Number(typed);
      const valid = /^\d*$/.test(typed) && quantity <= line.left;
      return { ...line, typed, quantity: valid ? quantity : 0, valid };
    });
  const amount = lines.reduce((sum, line) => sum + refundPaise(line.item, line.quantity), 0) / 100;
  const chosen = lines.filter((line) => line.quantity > 0);
  const reasonMissing = reason.trim().length < 3;
  const ready = chosen.length > 0 && lines.every((line) => line.valid) && !reasonMissing;
  // Off what they still owe first; only the rest is money to give back.
  const owed = Math.max(0, detail.sale.total - detail.paid);
  const money = Math.max(0, Math.round((amount - owed) * 100) / 100);

  async function save() {
    setChecked(true);
    setFailure(null);
    if (!ready) return;
    try {
      await refund.mutateAsync({
        id: detail.sale.order_id,
        body: {
          request_id: requestId,
          items: chosen.map((line) => ({
            product_id: line.item.product_id,
            quantity: line.quantity,
          })),
          restock,
          reason,
          expected_amount: amount,
        },
      });
      onRefunded(amount);
    } catch (error) {
      setFailure(toApiError(error).message);
    }
  }

  return (
    <form
      noValidate
      className="flex flex-col gap-6"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <fieldset>
        <legend className="mb-2 text-lead font-semibold text-ink">What came back?</legend>
        <ul className="divide-y divide-rule border-y border-rule">
          {lines.map(({ item, left, typed, quantity, valid }) => (
            <li key={item.product_id} className="py-4">
              <div className="flex items-center gap-4">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-ui font-medium text-ink">{item.name}</p>
                  <p className="text-label text-ink-3">
                    {left} can be returned
                    {quantity > 0 && ` · ${rupees(refundPaise(item, quantity) / 100)}`}
                  </p>
                </div>
                <div className="w-20 shrink-0">
                  <Input
                    inputMode="numeric"
                    autoComplete="off"
                    placeholder="0"
                    aria-label={`Quantity of ${item.name} returned`}
                    aria-invalid={!valid}
                    value={typed}
                    onChange={(event) =>
                      setQuantities({
                        ...quantities,
                        [item.product_id]: event.target.value.trim(),
                      })
                    }
                  />
                </div>
              </div>
              {!valid && (
                <p role="alert" className="mt-2 text-label text-trouble">
                  Enter a whole number, up to {left}.
                </p>
              )}
            </li>
          ))}
        </ul>
        {checked && chosen.length === 0 && (
          <p role="alert" className="mt-2 text-label text-trouble">
            Enter how many came back.
          </p>
        )}
      </fieldset>

      <label className="flex cursor-pointer items-start gap-2 text-ui text-ink">
        <input
          type="checkbox"
          className="mt-1 size-4 accent-brand"
          checked={restock}
          onChange={(event) => setRestock(event.target.checked)}
        />
        <span>
          Put them back in stock
          <span className="block text-label text-ink-3">
            Clear this for damaged goods that can’t be sold again.
          </span>
        </span>
      </label>

      <Field label="Reason" error={checked && reasonMissing ? "Say why, in a few words." : null}>
        <Input
          maxLength={200}
          autoComplete="off"
          placeholder="For example: wrong model"
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      </Field>

      <div aria-live="polite">
        <p className="flex items-baseline justify-between gap-4">
          <span className="text-ui text-ink-2">Refund</span>
          <span className="text-title font-semibold tabular-nums text-ink">{rupees(amount)}</span>
        </p>
        {amount > 0 && (
          <Notice tone="info" className="mt-4">
            {money > 0 && detail.payment_method
              ? `Give the customer ${rupees(money)} back by ${paymentLabel(detail.payment_method)}, the way they paid. NEXORA records it, but doesn’t send money.`
              : "This lowers what the customer still owes. No money goes back."}
          </Notice>
        )}
      </div>

      {failure && <Notice tone="trouble">{failure}</Notice>}
      <div className="flex gap-2">
        <Button type="submit" variant="primary" loading={refund.isPending}>
          Record refund
        </Button>
        <Button onClick={onCancel}>Back</Button>
      </div>
    </form>
  );
}
