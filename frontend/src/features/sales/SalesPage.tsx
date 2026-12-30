import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import { Plus, ReceiptText } from "lucide-react";

import { can } from "@/features/auth/permissions";
import { useUser } from "@/features/auth/useSession";
import {
  Button,
  Dialog,
  DrawerContent,
  EmptyState,
  Notice,
  Page,
  PageHeader,
  Skeleton,
  TBody,
  THead,
  Table,
  Td,
  Th,
  Tr,
  useToast,
} from "@/ui";

import { SaleDetail } from "./SaleDetail";
import { SaleForm } from "./SaleForm";
import { SaleStatus } from "./SaleStatus";
import {
  PAGE_SIZE,
  formatDay,
  rupees,
  salesSearch,
  useSale,
  useSaleOptions,
  useSales,
  type Sale,
} from "./sales";

export function SalesPage() {
  const search = salesSearch.parse(useRouterState({ select: (state) => state.location.search }));
  const navigate = useNavigate();
  const sells = can(useUser(), "sales:record");
  const page = search.page ?? 1;
  const sales = useSales(page);
  const pages = Math.max(1, Math.ceil((sales.data?.total ?? 0) / PAGE_SIZE));

  function go(next: { page?: number; open?: "new" | number }, replace = false) {
    void navigate({
      to: "/sales",
      search: {
        ...(next.page && next.page > 1 ? { page: next.page } : {}),
        ...(next.open ? { open: next.open } : {}),
      },
      replace,
    });
  }

  const add = sells && (
    <Button
      variant="primary"
      icon={<Plus aria-hidden="true" className="size-4" />}
      onClick={() => go({ page, open: "new" })}
    >
      New sale
    </Button>
  );

  return (
    <Page title="Sales" width="wide">
      <PageHeader
        eyebrow="Sales"
        title="Sales"
        description={
          sells
            ? "Record a sale and NEXORA updates the stock, the invoice and the accounts with it. Open one below to cancel it on the same day."
            : "The sales recorded in NEXORA. Open one to refund goods a customer brought back."
        }
        actions={add}
      />
      <div className="mt-8">
        {sales.isPending ? (
          <div role="status">
            <span className="sr-only">Loading sales</span>
            <Skeleton className="h-72" />
          </div>
        ) : sales.isError ? (
          <Notice
            tone="trouble"
            title="Sales didn’t load"
            requestId={sales.error.requestId}
            action={
              <Button size="sm" onClick={() => void sales.refetch()}>
                Try again
              </Button>
            }
          >
            {sales.error.message}
          </Notice>
        ) : sales.data.sales.length === 0 ? (
          <EmptyState
            className="rounded-lg border border-dashed border-rule-strong"
            icon={<ReceiptText aria-hidden="true" />}
            title="No sales recorded here yet"
            description="Older sales came with the company’s data. Ask the assistant about those."
          />
        ) : (
          <>
            <SalesTable sales={sales.data.sales} page={page} />
            <div className="mt-4 flex flex-wrap items-center justify-between gap-3">
              <p className="text-label text-ink-3" aria-live="polite">
                {sales.data.total} {sales.data.total === 1 ? "sale" : "sales"}
                {pages > 1 && ` · page ${page} of ${pages}`}
              </p>
              {pages > 1 && (
                <div className="flex gap-2">
                  <Button size="sm" disabled={page <= 1} onClick={() => go({ page: page - 1 })}>
                    Previous
                  </Button>
                  <Button size="sm" disabled={page >= pages} onClick={() => go({ page: page + 1 })}>
                    Next
                  </Button>
                </div>
              )}
            </div>
          </>
        )}
      </div>

      <Dialog
        open={search.open === "new" ? sells : search.open !== undefined}
        onOpenChange={(isOpen) => {
          if (!isOpen) go({ page }, true);
        }}
      >
        {search.open === "new"
          ? sells && <NewSale onClose={() => go({}, true)} />
          : search.open !== undefined && <SalePanel key={search.open} id={search.open} />}
      </Dialog>
    </Page>
  );
}

function SalePanel({ id }: { id: number }) {
  const detail = useSale(id);
  return (
    <DrawerContent title={`Order ${id}`}>
      {detail.isPending ? (
        <Skeleton className="h-64" />
      ) : detail.isError ? (
        <Notice tone="trouble" title="This sale didn’t load">
          {detail.error.message}
        </Notice>
      ) : (
        <SaleDetail detail={detail.data} />
      )}
    </DrawerContent>
  );
}

function NewSale({ onClose }: { onClose: () => void }) {
  const options = useSaleOptions();
  const toast = useToast();
  return (
    <DrawerContent
      width="lg"
      title="New sale"
      description="For goods the customer is taking now. Check it first: a recorded sale can’t be edited, only cancelled the same day or refunded."
    >
      {options.isPending ? (
        <Skeleton className="h-64" />
      ) : options.isError ? (
        <Notice tone="trouble" title="The form didn’t load">
          {options.error.message}
        </Notice>
      ) : options.data.branches.length === 0 ? (
        <Notice tone="attention" title="You have no branch to sell from">
          Ask an administrator to set your branch access.
        </Notice>
      ) : (
        <SaleForm
          options={options.data}
          onCancel={onClose}
          onRecorded={(sale) => {
            toast({
              tone: "good",
              title: `Order ${sale.order_id} is recorded.`,
              description: `${rupees(sale.total)}, invoice ${sale.invoice_id}.`,
            });
            onClose();
          }}
        />
      )}
    </DrawerContent>
  );
}

function SalesTable({ sales, page }: { sales: Sale[]; page: number }) {
  return (
    <Table density="compact" caption="Sales recorded in NEXORA, newest first">
      <THead>
        <Tr>
          <Th>Order</Th>
          <Th className="hidden md:table-cell">Branch</Th>
          <Th className="hidden sm:table-cell">Payment</Th>
          <Th className="w-36 text-right">Total</Th>
        </Tr>
      </THead>
      <TBody>
        {sales.map((sale) => (
          <Tr key={sale.order_id}>
            <Td className="max-w-0">
              <Link
                to="/sales"
                search={{ ...(page > 1 ? { page } : {}), open: sale.order_id }}
                className="block truncate rounded-sm font-medium text-ink underline-offset-4 hover:underline"
              >
                {sale.customer}
              </Link>
              <span className="block truncate text-label text-ink-3">
                Order {sale.order_id} · {formatDay(sale.order_date)}
              </span>
            </Td>
            <Td className="hidden max-w-0 md:table-cell">
              <span className="block truncate text-ink">{sale.branch.name}</span>
              <span className="block truncate text-label text-ink-3">By {sale.recorded_by}</span>
            </Td>
            <Td className="hidden sm:table-cell">
              <SaleStatus sale={sale} />
            </Td>
            <Td className="text-right tabular-nums">
              <span className="block text-ink">{rupees(sale.total)}</span>
              <span className="block text-label text-ink-3">
                {sale.units} {sale.units === 1 ? "unit" : "units"}
              </span>
            </Td>
          </Tr>
        ))}
      </TBody>
    </Table>
  );
}
