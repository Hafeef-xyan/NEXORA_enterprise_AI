import { Ban, Undo2 } from "lucide-react";
import { useId, useState, type ReactNode } from "react";

import { toApiError } from "@/lib/api/errors";
import {
  Button,
  Dialog,
  DialogClose,
  DialogContent,
  DialogTrigger,
  Field,
  Input,
  Notice,
  useToast,
} from "@/ui";

import { RefundForm } from "./RefundForm";
import {
  formatDay,
  paymentLabel,
  rupees,
  useCancelSale,
  type RefundRecord,
  type SaleDetail as Detail,
} from "./sales";
import { SaleStatus } from "./SaleStatus";

export function SaleDetail({ detail }: { detail: Detail }) {
  const [refunding, setRefunding] = useState(false);
  const toast = useToast();
  const { sale } = detail;

  if (refunding) {
    return (
      <RefundForm
        detail={detail}
        onCancel={() => setRefunding(false)}
        onRefunded={(amount) => {
          setRefunding(false);
          toast({ tone: "good", title: `Refunded ${rupees(amount)} of order ${sale.order_id}.` });
        }}
      />
    );
  }

  return (
    <div className="flex flex-col">
      <Section title="Sale" action={<SaleStatus sale={sale} />}>
        <dl className="grid grid-cols-[8rem_1fr] gap-x-4 gap-y-2 text-ui">
          <Row label="Customer">{sale.customer}</Row>
          <Row label="Branch">{sale.branch.name}</Row>
          <Row label="Sale date">{formatDay(sale.order_date)}</Row>
          <Row label="Invoice">{sale.invoice_id}</Row>
          <Row label="Paid by">
            {detail.payment_method ? paymentLabel(detail.payment_method) : "Not paid yet"}
          </Row>
          <Row label="Recorded by">{sale.recorded_by}</Row>
        </dl>
        {sale.cancelled && (
          <Notice tone="info" title={`Cancelled by ${detail.cancelled_by}`} className="mt-5">
            {detail.cancel_reason}
          </Notice>
        )}
      </Section>

      <Section title="Products">
        <ul className="divide-y divide-rule">
          {detail.items.map((item) => (
            <li key={item.product_id} className="flex justify-between gap-4 py-3 first:pt-0">
              <div className="min-w-0">
                <p className="truncate text-ui font-medium text-ink">{item.name}</p>
                <p className="text-label text-ink-3">
                  {item.quantity} × {rupees(item.unit_price)}
                  {item.returned > 0 && ` · ${item.returned} returned`}
                </p>
              </div>
              <span className="text-ui tabular-nums text-ink">{rupees(item.charged)}</span>
            </li>
          ))}
        </ul>
        <dl className="mt-3 flex flex-col gap-1 border-t border-rule pt-3 text-ui">
          <Sum label="Total">{rupees(sale.total)}</Sum>
          {sale.refunded > 0 && (
            <>
              <Sum label="Refunded">−{rupees(sale.refunded)}</Sum>
              <Sum label="Left">{rupees(sale.total - sale.refunded)}</Sum>
            </>
          )}
        </dl>
      </Section>

      {detail.refunds.length > 0 && (
        <Section title="Refunds">
          <ul className="divide-y divide-rule">
            {detail.refunds.map((refund) => (
              <RefundRow key={refund.order_id} refund={refund} />
            ))}
          </ul>
        </Section>
      )}

      {detail.can_refund && (
        <Section title="Goods brought back?">
          <p className="mb-4 text-ui text-ink-2">
            Check their condition first. You can refund all of them or some.
          </p>
          <Button
            icon={<Undo2 aria-hidden="true" className="size-4" />}
            onClick={() => setRefunding(true)}
          >
            Refund goods
          </Button>
        </Section>
      )}

      {detail.can_cancel && (
        <Section title="Recorded by mistake?">
          <p className="mb-4 text-ui text-ink-2">
            You can cancel this sale until the end of today. After that, Finance can refund it.
          </p>
          <CancelDialog detail={detail} />
        </Section>
      )}
    </div>
  );
}

function RefundRow({ refund }: { refund: RefundRecord }) {
  return (
    <li className="flex justify-between gap-4 py-3 first:pt-0 last:pb-0">
      <div className="min-w-0">
        <p className="text-ui break-words text-ink">{refund.reason}</p>
        <p className="text-label text-ink-3">
          {formatDay(refund.day)} · {refund.units} {refund.units === 1 ? "unit" : "units"},{" "}
          {refund.restocked ? "back in stock" : "not put back in stock"} · By {refund.refunded_by}
        </p>
      </div>
      <span className="text-ui tabular-nums text-ink">{rupees(refund.amount)}</span>
    </li>
  );
}

function CancelDialog({ detail }: { detail: Detail }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const cancel = useCancelSale();
  const toast = useToast();
  const formId = useId();
  const { sale } = detail;

  async function save() {
    if (reason.trim().length < 3) {
      setError("Say why, in a few words.");
      return;
    }
    setError(null);
    try {
      await cancel.mutateAsync({ id: sale.order_id, reason });
      toast({ tone: "good", title: `Order ${sale.order_id} is cancelled.` });
      setOpen(false);
    } catch (failure) {
      setError(toApiError(failure).message);
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button variant="danger" icon={<Ban aria-hidden="true" className="size-4" />}>
          Cancel this sale
        </Button>
      </DialogTrigger>
      <DialogContent
        title={`Cancel order ${sale.order_id}?`}
        description="The goods go back in stock, and the invoice, payment and accounts are undone. This can’t be reversed."
        footer={
          <>
            <DialogClose asChild>
              <Button>Keep it</Button>
            </DialogClose>
            <Button type="submit" form={formId} variant="danger" loading={cancel.isPending}>
              Cancel sale
            </Button>
          </>
        }
      >
        <form
          id={formId}
          noValidate
          className="flex flex-col gap-4 py-2"
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          {detail.payment_method && (
            <Notice tone="attention">
              Give the customer their {rupees(detail.paid)} back by{" "}
              {paymentLabel(detail.payment_method)}. NEXORA records it, but doesn’t send money.
            </Notice>
          )}
          <Field label="Reason" error={error}>
            <Input
              maxLength={200}
              autoComplete="off"
              placeholder="For example: entered twice"
              value={reason}
              onChange={(event) => setReason(event.target.value)}
            />
          </Field>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function Section({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section aria-labelledby={id} className="border-b border-rule py-6 first:pt-1 last:border-b-0">
      <div className="mb-4 flex items-center justify-between gap-3">
        <h3 id={id} className="text-lead font-semibold text-ink">
          {title}
        </h3>
        {action}
      </div>
      {children}
    </section>
  );
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <>
      <dt className="text-ink-3">{label}</dt>
      <dd className="min-w-0 break-words text-ink">{children}</dd>
    </>
  );
}

function Sum({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex justify-between gap-4">
      <dt className="text-ink-2">{label}</dt>
      <dd className="font-medium tabular-nums text-ink">{children}</dd>
    </div>
  );
}
