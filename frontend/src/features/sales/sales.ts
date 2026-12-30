/**
 * Recording sales: the server's choices, the two searches, the sale
 * being written, and undoing one. The server works out the money again and refuses a
 * total that differs from the one shown here.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { z } from "zod";

import { api, unwrap, type Schema } from "@/lib/api/client";

export type Sale = Schema<"Sale">;
export type SaleDetail = Schema<"SaleDetail">;
export type SoldItem = Schema<"SoldItem">;
export type RefundRecord = Schema<"SaleRefund">;
export type SaleOptions = Schema<"SaleOptions">;
export type SaleCustomer = Schema<"SaleCustomer">;
export type SaleProduct = Schema<"SaleProduct">;
export type PaymentMethod = NonNullable<Schema<"RecordSaleRequest">["payment_method"]>;

export const PAGE_SIZE = 50;

export const PAYMENT_LABELS: Record<PaymentMethod, string> = {
  cash: "Cash",
  UPI: "UPI",
  card: "Credit card",
  debit_card: "Debit card",
  net_banking: "Net banking",
  bank_transfer: "Bank transfer",
};

export const salesSearch = z.object({
  page: z.coerce.number().int().min(2).max(10_000).optional().catch(undefined),
  open: z
    .union([z.literal("new"), z.coerce.number().int().positive()])
    .optional()
    .catch(undefined),
});

export interface Line {
  product: SaleProduct;
  /** As typed; checked by lineError. */
  quantity: string;
  discount: string;
}

export function lineError(line: Line, maxDiscount: number): string | null {
  if (!/^\d+$/.test(line.quantity) || Number(line.quantity) < 1) return "Enter a whole quantity.";
  if (Number(line.quantity) > line.product.in_stock) {
    return line.product.in_stock === 0
      ? "Out of stock in this branch."
      : `Only ${line.product.in_stock} in stock.`;
  }
  const discount = line.discount || "0";
  if (!/^\d+(\.\d{1,2})?$/.test(discount) || Number(discount) > maxDiscount) {
    return `The discount goes from 0 to ${maxDiscount}%.`;
  }
  return null;
}

/** In paise, so it is exact: the server compares it to the paisa. Rounds
 * a half up, as the server does. */
export function linePaise(line: Line): number {
  const full = Math.round(line.product.price * 100) * (Number(line.quantity) || 0);
  const hundredths = Math.round((Number(line.discount) || 0) * 100);
  return full - Math.floor((full * hundredths + 5000) / 10_000);
}

/** What `quantity` more of a sold item give back, in paise: a share of
 * what was charged, worked out from the running total as the server does. */
export function refundPaise(item: SoldItem, quantity: number): number {
  const charged = Math.round(item.charged * 100);
  const share = (units: number) =>
    Math.floor((2 * charged * units + item.quantity) / (2 * item.quantity));
  return share(item.returned + quantity) - share(item.returned);
}

/** The ERP's own sales may hold a method this app doesn't offer. */
export function paymentLabel(method: string): string {
  return (PAYMENT_LABELS as Record<string, string>)[method] ?? method;
}

const money = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
});

export function rupees(amount: number): string {
  return money.format(amount);
}

const dayFormat = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  year: "numeric",
  timeZone: "UTC",
});

export function formatDay(day: string): string {
  return dayFormat.format(new Date(`${day}T00:00:00Z`));
}

/** True when a sale on `day` would pull the briefing and alerts forward
 * past a gap in the data. */
export function movesTheCalendar(day: string, latest: string | null): boolean {
  return latest !== null && Date.parse(day) - Date.parse(latest) > 31 * 86_400_000;
}

// --- Queries -------------------------------------------------------------

export function useSales(page: number) {
  return useQuery({
    queryKey: ["sales", "list", page],
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/v1/sales", {
          signal,
          params: { query: { limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
}

export function useSale(id: number) {
  return useQuery({
    queryKey: ["sales", "detail", id],
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/v1/sales/{order_id}", { signal, params: { path: { order_id: id } } })),
  });
}

export function useSaleOptions() {
  return useQuery({
    queryKey: ["sales", "options"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/sales/options", { signal })),
  });
}

export function useCustomerSearch(q: string) {
  return useQuery({
    queryKey: ["sales", "customers", q],
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/v1/sales/customers", { signal, params: { query: { q } } })),
    enabled: q.length >= 2,
    placeholderData: keepPreviousData,
  });
}

export function useProductSearch(branchId: number, q: string) {
  return useQuery({
    queryKey: ["sales", "products", branchId, q],
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/v1/sales/products", {
          signal,
          params: { query: { branch_id: branchId, q } },
        }),
      ),
    enabled: q.length >= 2,
    placeholderData: keepPreviousData,
  });
}

export function useRecordSale() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: Schema<"RecordSaleRequest">) => unwrap(api.POST("/api/v1/sales", { body })),
    // Stock, insights, the briefing and alerts all changed with it.
    onSuccess: () => void queryClient.invalidateQueries(),
    // Refused: prices or stock aren't what the searches said.
    onError: () => void queryClient.invalidateQueries({ queryKey: ["sales", "products"] }),
  });
}

export function useCancelSale() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, reason }: { id: number; reason: string }) =>
      unwrap(
        api.POST("/api/v1/sales/{order_id}/cancel", {
          params: { path: { order_id: id } },
          body: { reason },
        }),
      ),
    // Also when refused: the sale isn't what this screen showed.
    onSettled: () => void queryClient.invalidateQueries(),
  });
}

export function useRefundSale() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Schema<"RefundSaleRequest"> }) =>
      unwrap(
        api.POST("/api/v1/sales/{order_id}/refunds", {
          params: { path: { order_id: id } },
          body,
        }),
      ),
    onSettled: () => void queryClient.invalidateQueries(),
  });
}
