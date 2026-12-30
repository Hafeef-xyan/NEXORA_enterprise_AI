import { Ban, CircleCheck, Clock, Undo2 } from "lucide-react";

import { Badge } from "@/ui";

import { formatDay, type Sale } from "./sales";

export function SaleStatus({ sale }: { sale: Sale }) {
  if (sale.cancelled) {
    return (
      <Badge tone="neutral" icon={<Ban aria-hidden="true" className="size-3.5" />}>
        Cancelled
      </Badge>
    );
  }
  if (sale.refunded > 0) {
    return (
      <Badge tone="neutral" icon={<Undo2 aria-hidden="true" className="size-3.5" />}>
        {sale.refunded < sale.total ? "Part refunded" : "Refunded"}
      </Badge>
    );
  }
  if (sale.invoice_status === "paid") {
    return (
      <Badge tone="good" icon={<CircleCheck aria-hidden="true" className="size-3.5" />}>
        Paid
      </Badge>
    );
  }
  return (
    <Badge tone="attention" icon={<Clock aria-hidden="true" className="size-3.5" />}>
      Due {formatDay(sale.due_date)}
    </Badge>
  );
}
