import { useNavigate, useRouterState } from "@tanstack/react-router";
import { CalendarRange, ChartNoAxesCombined, MapPin } from "lucide-react";
import { useId, type ReactNode } from "react";

import { findAgent, type AgentId } from "@/lib/agents";
import { cx } from "@/lib/cx";
import {
  Button,
  EmptyState,
  Notice,
  Page,
  PageHeader,
  SegmentedControl,
  Select,
  Skeleton,
  TBody,
  THead,
  Table,
  Td,
  Th,
  Tr,
} from "@/ui";
import {
  BarList,
  ChartCard,
  ChartTooltip,
  ColumnChart,
  Meter,
  StatTile,
  type BarRow,
} from "@/ui/charts";

import {
  DEFAULT_YEAR,
  QUARTERS,
  count,
  coverageText,
  formatDate,
  inrAxis,
  inrExact,
  inrShort,
  insightsSearch,
  longMonth,
  monthLabel,
  outsideSpan,
  periodOf,
  share,
  useInsights,
  yearsIn,
  type Insights,
  type PeriodPart,
} from "./insights";

const PARTS: { value: PeriodPart; label: string }[] = [
  { value: "year", label: "Full year" },
  ...QUARTERS.map((quarter, index) => ({ value: quarter, label: `Q${index + 1}` })),
];

export function InsightsPage() {
  const search = insightsSearch.parse(useRouterState({ select: (state) => state.location.search }));
  const navigate = useNavigate();
  const year = search.year ?? DEFAULT_YEAR;
  const part = search.part ?? "year";
  const period = periodOf(year, part);
  const query = useInsights(period);
  const data = query.data;
  // Another period's figures stay on screen, faded, until these arrive.
  const stale = query.isPlaceholderData;

  function choose(next: { year?: number; part?: PeriodPart }) {
    const nextYear = next.year ?? year;
    const nextPart = next.part ?? part;
    void navigate({
      to: "/insights",
      search: {
        ...(nextYear === DEFAULT_YEAR ? {} : { year: nextYear }),
        ...(nextPart === "year" ? {} : { part: nextPart }),
      },
    });
  }

  return (
    <Page title="Insights" width="wide">
      <PageHeader
        eyebrow="Workspace"
        title="Insights"
        description="Headline figures for each area your role covers, from the same queries the agents answer with."
      />

      <div className="mt-8 flex flex-wrap items-center gap-x-4 gap-y-3">
        <SegmentedControl
          label="Period"
          value={part}
          onChange={(value: PeriodPart) => choose({ part: value })}
          options={PARTS}
        />
        <label className="flex items-center gap-2 text-label text-ink-2">
          <span>Year</span>
          <Select
            value={year}
            onChange={(event) => choose({ year: Number(event.target.value) })}
            className="w-28"
          >
            {yearsIn(data?.data_span).map((option) => (
              <option key={option} value={option}>
                {option}
              </option>
            ))}
          </Select>
        </label>
        {data && (
          <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-label text-ink-3">
            <span className="inline-flex items-center gap-1.5">
              <CalendarRange aria-hidden="true" className="size-4" />
              {formatDate(data.start_date)} to {formatDate(data.end_date)}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <MapPin aria-hidden="true" className="size-4" />
              {coverageText(data.branches_covered)}
            </span>
          </p>
        )}
      </div>

      <div className="mt-6">
        {data ? (
          <InsightsView data={data} dimmed={stale} />
        ) : query.isError ? (
          <Notice
            tone="trouble"
            title="Insights didn’t load"
            requestId={query.error.requestId}
            action={
              <Button size="sm" onClick={() => void query.refetch()}>
                Try again
              </Button>
            }
          >
            {query.error.message}
          </Notice>
        ) : (
          <InsightsLoading />
        )}
      </div>
    </Page>
  );
}

function InsightsLoading() {
  return (
    <div role="status" className="flex flex-col gap-4">
      <span className="sr-only">Loading figures…</span>
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[0, 1, 2, 3].map((index) => (
          <Skeleton key={index} className="h-24 rounded-lg" />
        ))}
      </div>
      <Skeleton className="h-80 rounded-lg" />
    </div>
  );
}

function InsightsView({ data, dimmed }: { data: Insights; dimmed: boolean }) {
  const period = { start: data.start_date, end: data.end_date };
  const partial = outsideSpan({ ...period, year: 0, part: "year", label: "" }, data.data_span);
  const nothing = Array.isArray(data.branches_covered) && data.branches_covered.length === 0;

  if (nothing) {
    return (
      <EmptyState
        className="rounded-lg border border-dashed border-rule-strong"
        icon={<MapPin aria-hidden="true" />}
        title="Your access covers no branch yet"
        description="Figures are limited to the branches your access level allows. Ask an administrator to assign you a branch."
      />
    );
  }

  return (
    <div className={cx("flex flex-col gap-12 transition-opacity", dimmed && "opacity-60")}>
      {partial && data.data_span.first && data.data_span.last && (
        <Notice tone="attention" title="Part of this period has no data">
          The sample company data runs from {formatDate(data.data_span.first)} to{" "}
          {formatDate(data.data_span.last)}, so months outside it count as zero.
        </Notice>
      )}
      {data.sales && <SalesSection sales={data.sales} />}
      {data.finance && <FinanceSection finance={data.finance} />}
      {data.operations && <OperationsSection operations={data.operations} />}
      {data.inventory && <InventorySection inventory={data.inventory} />}
      {data.hr && <HrSection hr={data.hr} />}
    </div>
  );
}

function Section({
  agent,
  title,
  note,
  children,
}: {
  agent: AgentId;
  title: string;
  note: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  const dot = findAgent(agent)!.dotClass;
  return (
    <section aria-labelledby={id} className="flex flex-col gap-4">
      <header className="flex flex-col gap-1">
        <h2 id={id} className="flex items-center gap-2 text-title font-semibold text-ink">
          <span aria-hidden="true" className={cx("size-2.5 rounded-full", dot)} />
          {title}
        </h2>
        <p className="text-ui text-ink-2">{note}</p>
      </header>
      {children}
    </section>
  );
}

function Tiles({ children }: { children: ReactNode }) {
  return <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">{children}</dl>;
}

function MoneyTile({
  label,
  amount,
  extra,
  children,
}: {
  label: string;
  amount: number;
  extra?: string;
  children?: ReactNode;
}) {
  return (
    <StatTile
      label={label}
      value={inrShort(amount)}
      detail={extra ? `${inrExact(amount)} · ${extra}` : inrExact(amount)}
    >
      {children}
    </StatTile>
  );
}

// --- Sales -----------------------------------------------------------------

function SalesSection({ sales }: { sales: NonNullable<Insights["sales"]> }) {
  return (
    <Section
      agent="sales"
      title="Sales"
      note={`Orders that are ${sales.included_statuses.join(" or ")}, by order date.`}
    >
      <Tiles>
        <MoneyTile label="Revenue" amount={sales.total_revenue} />
        <StatTile label="Orders" value={count(sales.order_count)} />
        <MoneyTile label="Average order" amount={sales.average_order_value} />
        <StatTile
          label="Branches"
          value={count(sales.by_branch.length)}
          detail={
            sales.by_branch[0]
              ? `Highest: ${sales.by_branch[0].branch_name}`
              : "No orders in this period"
          }
        />
      </Tiles>
      <MonthlyMoney
        title="Revenue by month"
        agent="sales"
        rows={sales.by_month.map((month) => ({
          month: month.month,
          amount: month.revenue,
          extra: `${count(month.order_count)} orders`,
        }))}
        what="revenue"
      />
      <div className="grid gap-4 lg:grid-cols-2">
        {sales.by_branch.length > 1 && (
          <MoneyBars
            title="Revenue by branch"
            agent="sales"
            caption="Revenue by branch"
            nameHeader="Branch"
            rows={sales.by_branch.map((branch) => ({
              key: branch.branch_name,
              name: branch.branch_name,
              amount: branch.revenue,
              extra: `${count(branch.order_count)} orders`,
            }))}
            total={sales.total_revenue}
          />
        )}
        <TopProducts sales={sales} />
      </div>
    </Section>
  );
}

function TopProducts({ sales }: { sales: NonNullable<Insights["sales"]> }) {
  const dot = findAgent("sales")!.dotClass;
  const rows: BarRow[] = sales.top_products.map((product) => ({
    key: product.product_name,
    label: product.product_name,
    value: product.units_sold,
    valueLabel: `${count(product.units_sold)} units`,
    barClass: dot,
    description: `${product.product_name}: ${count(product.units_sold)} units, ${inrExact(product.gross_sales)} before discounts.`,
    tooltip: (
      <ChartTooltip
        title={product.product_name}
        rows={[
          { label: "units sold", value: count(product.units_sold), keyClass: dot },
          { label: "before discounts", value: inrShort(product.gross_sales) },
        ]}
      />
    ),
  }));
  return (
    <ChartCard
      headingLevel={3}
      title="Top products"
      finding={
        sales.top_products[0]
          ? `${sales.top_products[0].product_name} sold the most units.`
          : "No products sold in this period."
      }
      chart={<BarList label="Top products by units sold" rows={rows} />}
      table={
        <Table density="compact" caption="Top products by units sold">
          <THead>
            <Tr>
              <Th>Product</Th>
              <Th numeric>Units</Th>
              <Th numeric>Before discounts</Th>
            </Tr>
          </THead>
          <TBody>
            {sales.top_products.map((product) => (
              <Tr key={product.product_name}>
                <Td>{product.product_name}</Td>
                <Td numeric>{count(product.units_sold)}</Td>
                <Td numeric>{inrExact(product.gross_sales)}</Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      }
    />
  );
}

// --- Finance ---------------------------------------------------------------

function FinanceSection({ finance }: { finance: NonNullable<Insights["finance"]> }) {
  const fill = findAgent("finance")!.dotClass;
  const net = finance.incoming_payments - finance.outgoing_payments;
  return (
    <Section
      agent="finance"
      title="Finance"
      note="Invoices and bills dated in the period, and the payments made in it."
    >
      <Tiles>
        <MoneyTile
          label="Invoiced"
          amount={finance.total_invoiced}
          extra={`${count(finance.invoice_count)} invoices`}
        />
        <MoneyTile
          label="Collected on those invoices"
          amount={finance.total_received}
          extra={`${share(finance.total_received, finance.total_invoiced)} of invoiced`}
        >
          <Meter
            value={finance.total_invoiced > 0 ? finance.total_received / finance.total_invoiced : 0}
            label="Share of invoiced amounts collected"
            fillClass={fill}
            trackClass="bg-sunk"
          />
        </MoneyTile>
        <MoneyTile
          label="Billed by vendors"
          amount={finance.total_billed}
          extra={`${count(finance.bill_count)} bills`}
        />
        <MoneyTile
          label="Paid on those bills"
          amount={finance.total_paid}
          extra={`${share(finance.total_paid, finance.total_billed)} of billed`}
        >
          <Meter
            value={finance.total_billed > 0 ? finance.total_paid / finance.total_billed : 0}
            label="Share of billed amounts paid"
            fillClass={fill}
            trackClass="bg-sunk"
          />
        </MoneyTile>
        <MoneyTile label="Still to collect" amount={finance.receivables_outstanding} />
        <MoneyTile label="Still to pay" amount={finance.payables_outstanding} />
        <MoneyTile label="Payments in" amount={finance.incoming_payments} />
        <MoneyTile
          label="Payments out"
          amount={finance.outgoing_payments}
          extra={`net ${net < 0 ? "" : "+"}${inrShort(net)}`}
        />
      </Tiles>
    </Section>
  );
}

// --- Operations ------------------------------------------------------------

function OperationsSection({ operations }: { operations: NonNullable<Insights["operations"]> }) {
  return (
    <Section
      agent="operations"
      title="Operations"
      note={`Purchase orders dated in the period, and ${operations.production_rule}.`}
    >
      <Tiles>
        <StatTile label="Purchase orders" value={count(operations.purchase_order_count)} />
        <MoneyTile label="Procurement value" amount={operations.total_procurement_value} />
        <StatTile label="Production orders" value={count(operations.production_order_count)} />
        <StatTile
          label="Planned to produce"
          value={`${count(operations.total_planned_quantity)} units`}
        />
      </Tiles>
      {operations.top_vendors.length > 0 && (
        <MoneyBars
          title="Top vendors"
          agent="operations"
          caption="Top vendors by procurement value"
          nameHeader="Vendor"
          rows={operations.top_vendors.map((vendor) => ({
            key: vendor.vendor_name,
            name: vendor.vendor_name,
            amount: vendor.total_procurement_value,
            extra: `${count(vendor.purchase_order_count)} purchase orders`,
          }))}
          total={operations.total_procurement_value}
        />
      )}
    </Section>
  );
}

// --- Inventory -------------------------------------------------------------

function InventorySection({ inventory }: { inventory: NonNullable<Insights["inventory"]> }) {
  return (
    <Section
      agent="inventory"
      title="Inventory"
      note="Current stock: the latest recorded quantities, whatever period is picked."
    >
      <Tiles>
        <MoneyTile label="Stock value at cost" amount={inventory.estimated_inventory_cost} />
        <StatTile label="Units in stock" value={count(inventory.total_stock_quantity)} />
        <StatTile label="Products stocked" value={count(inventory.product_count)} />
        <StatTile label="Warehouses" value={count(inventory.warehouse_count)} />
      </Tiles>
    </Section>
  );
}

// --- HR ----------------------------------------------------------------------

function HrSection({ hr }: { hr: NonNullable<Insights["hr"]> }) {
  return (
    <Section
      agent="hr"
      title="HR"
      note={`Headcount is current; payroll counts ${hr.payroll_rule}; late means ${hr.late_rule}.`}
    >
      <Tiles>
        <StatTile
          label="Employees"
          value={count(hr.employee_count)}
          detail={`${inrShort(hr.total_monthly_salary)} a month in salaries`}
        />
        <MoneyTile label="Payroll, gross" amount={hr.payroll_gross} />
        <MoneyTile
          label="Payroll, net"
          amount={hr.payroll_net}
          extra={`${inrShort(hr.payroll_gross - hr.payroll_net)} deducted`}
        />
        <StatTile
          label="Late arrivals"
          value={`${hr.late_arrival_rate_percent}%`}
          detail="of attendance days"
        />
      </Tiles>
      <MonthlyMoney
        title="Payroll by month"
        agent="hr"
        rows={hr.by_month.map((month) => ({ month: month.month, amount: month.gross_salary }))}
        what="gross payroll"
      />
    </Section>
  );
}

// --- Shared charts -----------------------------------------------------------

function MonthlyMoney({
  title,
  agent,
  rows,
  what,
}: {
  title: string;
  agent: AgentId;
  rows: { month: string; amount: number; extra?: string }[];
  what: string;
}) {
  const label = findAgent(agent)!.label;
  const dot = findAgent(agent)!.dotClass;
  const fill = findAgent(agent)!.fillClass;
  const best = rows.reduce<(typeof rows)[number] | null>(
    (top, row) => (top === null || row.amount > top.amount ? row : top),
    null,
  );

  if (rows.every((row) => row.amount === 0)) {
    return (
      <EmptyState
        className="rounded-lg border border-dashed border-rule-strong"
        icon={<ChartNoAxesCombined aria-hidden="true" />}
        title={`No ${what} in this period`}
        description="Pick another period: the sample data runs from August 2016 to August 2018."
      />
    );
  }

  return (
    <ChartCard
      headingLevel={3}
      title={title}
      finding={best ? `Highest in ${longMonth(best.month)}: ${inrShort(best.amount)}.` : undefined}
      chart={
        <ColumnChart
          label={`${label} ${what} by month`}
          series={[{ key: "amount", label: what, fillClass: fill }]}
          columns={rows.map((row) => ({
            key: row.month,
            label: monthLabel(row.month),
            values: [row.amount],
          }))}
          formatValue={inrAxis}
          tooltip={(index) => {
            const row = rows[index]!;
            return (
              <ChartTooltip
                title={longMonth(row.month)}
                rows={[{ label: what, value: inrExact(row.amount), keyClass: dot }]}
                footer={row.extra}
              />
            );
          }}
          describe={(index) => {
            const row = rows[index]!;
            return `${longMonth(row.month)}: ${inrExact(row.amount)}${row.extra ? `, ${row.extra}` : ""}.`;
          }}
        />
      }
      table={
        <Table density="compact" caption={`${title}`}>
          <THead>
            <Tr>
              <Th>Month</Th>
              <Th numeric>{what.charAt(0).toUpperCase() + what.slice(1)}</Th>
              {rows.some((row) => row.extra) && <Th numeric>Detail</Th>}
            </Tr>
          </THead>
          <TBody>
            {rows.map((row) => (
              <Tr key={row.month}>
                <Td>{longMonth(row.month)}</Td>
                <Td numeric>{inrExact(row.amount)}</Td>
                {rows.some((other) => other.extra) && <Td numeric>{row.extra}</Td>}
              </Tr>
            ))}
          </TBody>
        </Table>
      }
    />
  );
}

function MoneyBars({
  title,
  agent,
  caption,
  nameHeader,
  rows,
  total,
}: {
  title: string;
  agent: AgentId;
  caption: string;
  nameHeader: string;
  rows: { key: string; name: string; amount: number; extra: string }[];
  total: number;
}) {
  const dot = findAgent(agent)!.dotClass;
  const bars: BarRow[] = rows.map((row) => ({
    key: row.key,
    label: row.name,
    value: row.amount,
    valueLabel: inrShort(row.amount),
    barClass: dot,
    description: `${row.name}: ${inrExact(row.amount)}, ${share(row.amount, total)} of the total, ${row.extra}.`,
    tooltip: (
      <ChartTooltip
        title={row.name}
        rows={[
          { label: "amount", value: inrExact(row.amount), keyClass: dot },
          { label: "of the total", value: share(row.amount, total) },
        ]}
        footer={row.extra}
      />
    ),
  }));
  const top = rows[0];

  return (
    <ChartCard
      headingLevel={3}
      title={title}
      finding={top ? `${top.name}: ${share(top.amount, total)} of the total.` : undefined}
      chart={<BarList label={caption} rows={bars} />}
      table={
        <Table density="compact" caption={caption}>
          <THead>
            <Tr>
              <Th>{nameHeader}</Th>
              <Th numeric>Amount</Th>
              <Th numeric>Of the total</Th>
              <Th numeric>Detail</Th>
            </Tr>
          </THead>
          <TBody>
            {rows.map((row) => (
              <Tr key={row.key}>
                <Td>{row.name}</Td>
                <Td numeric>{inrExact(row.amount)}</Td>
                <Td numeric>{share(row.amount, total)}</Td>
                <Td numeric>{row.extra}</Td>
              </Tr>
            ))}
          </TBody>
        </Table>
      }
    />
  );
}
