from datetime import date
from typing import Literal

from pydantic import BaseModel


class DataSpan(BaseModel):
    first: str | None
    last: str | None


class MonthRevenue(BaseModel):
    month: str
    revenue: float
    order_count: int


class BranchRevenue(BaseModel):
    branch_name: str
    revenue: float
    order_count: int


class TopProduct(BaseModel):
    product_name: str
    units_sold: float
    gross_sales: float


class SalesInsights(BaseModel):
    total_revenue: float
    order_count: int
    average_order_value: float
    included_statuses: list[str]
    by_branch: list[BranchRevenue]
    by_month: list[MonthRevenue]
    top_products: list[TopProduct]


class FinanceInsights(BaseModel):
    total_invoiced: float
    total_received: float
    receivables_outstanding: float
    invoice_count: int
    total_billed: float
    total_paid: float
    payables_outstanding: float
    bill_count: int
    incoming_payments: float
    outgoing_payments: float


class TopVendor(BaseModel):
    vendor_name: str
    purchase_order_count: int
    total_procurement_value: float


class OperationsInsights(BaseModel):
    purchase_order_count: int
    total_procurement_value: float
    production_order_count: int
    total_planned_quantity: float
    production_rule: str
    top_vendors: list[TopVendor]


class InventoryInsights(BaseModel):
    as_of: str
    product_count: int
    warehouse_count: int
    total_stock_quantity: float
    estimated_inventory_cost: float


class MonthPayroll(BaseModel):
    month: str
    gross_salary: float


class HrInsights(BaseModel):
    employee_count: int
    total_monthly_salary: float
    payroll_gross: float
    payroll_net: float
    payroll_rule: str
    late_arrival_rate_percent: float
    late_rule: str
    by_month: list[MonthPayroll]


class InsightsOverview(BaseModel):
    """One period's figures for each area the caller's role can read,
    limited to their branches. An area they can't read is null."""

    start_date: str
    end_date: str
    branches_covered: str | list[str]
    data_span: DataSpan
    sales: SalesInsights | None
    finance: FinanceInsights | None
    operations: OperationsInsights | None
    inventory: InventoryInsights | None
    hr: HrInsights | None


BriefingArea = Literal["sales", "finance", "operations", "inventory", "hr"]


class BriefingFigure(BaseModel):
    area: BriefingArea
    key: Literal[
        "revenue",
        "orders",
        "top_branch",
        "top_product",
        "invoiced",
        "unpaid",
        "purchases",
        "production",
        "stock_units",
        "stock_value",
        "employees",
        "late",
    ]
    unit: Literal["inr", "count", "percent"]
    value: float
    # The same days of the month before, where comparing makes sense.
    previous: float | None = None
    # Which branch or product the figure is about.
    name: str | None = None


class Briefing(BaseModel):
    """The month up to the last day with records, for each area the
    caller's role can read, limited to their branches."""

    as_of: str
    # False when the records stop before yesterday (the sample data).
    up_to_date: bool
    start_date: str
    previous_start: str
    previous_end: str
    branches_covered: str | list[str]
    areas: list[BriefingArea]
    figures: list[BriefingFigure]


AlertRule = Literal[
    "low_stock", "production_late", "orders_waiting", "invoices_overdue", "bills_due"
]


class AlertRecord(BaseModel):
    id: int
    branch: str
    # The product, for stock and production.
    name: str | None = None
    quantity: float | None = None
    # How long the stock lasts at the last 30 days' sales.
    days_left: int | None = None
    # What is still to pay, or the order's value.
    amount: float | None = None
    # The due, order or end date.
    day: date | None = None


class Alert(BaseModel):
    rule: AlertRule
    area: BriefingArea
    count: int
    amount: float | None
    # Every record's id; `records` holds only the first few.
    ids: list[int]
    records: list[AlertRecord]


class Alerts(BaseModel):
    """What needs attention, by the rules the caller's role covers,
    limited to their branches."""

    as_of: date
    # False when the records stopped over a week ago (the sample data).
    up_to_date: bool
    branches_covered: str | list[str]
    low_stock_units: int
    rules: list[AlertRule]
    alerts: list[Alert]
