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
