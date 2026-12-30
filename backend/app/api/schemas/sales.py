from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.api.schemas.auth import BranchRef

PaymentMethod = Literal["cash", "UPI", "card", "debit_card", "net_banking", "bank_transfer"]


class SaleOptions(BaseModel):
    """What the form needs: where, which days, and the discount limit."""

    branches: list[BranchRef]
    today: date
    earliest_date: date
    # The newest order in the data. The briefing and alerts follow it, so
    # a sale long after it moves them to its month.
    latest_sale: date | None
    max_discount_percent: float


class SaleCustomer(BaseModel):
    id: int
    name: str
    phone: str
    email: str


class SaleProduct(BaseModel):
    id: int
    name: str
    sku: str
    price: float
    in_stock: int


class SaleItemRequest(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=10_000)
    discount_percent: Decimal = Field(default=Decimal(0), ge=0, le=100, decimal_places=2)


class NewCustomerRequest(BaseModel):
    name: str = Field(max_length=200)
    phone: str = Field(max_length=40)
    email: str = Field(max_length=254)
    address: str = Field(max_length=200)


class RecordSaleRequest(BaseModel):
    # Made by the client for each sale: sending it again records nothing new.
    request_id: UUID
    branch_id: int
    # One of the two.
    customer_id: int | None = None
    new_customer: NewCustomerRequest | None = None
    items: list[SaleItemRequest] = Field(min_length=1, max_length=50)
    sale_date: date
    # Leave out when the customer pays later.
    payment_method: PaymentMethod | None = None
    # The total the seller saw. A different one is refused.
    expected_total: Decimal = Field(ge=0, max_digits=14, decimal_places=2)

    @model_validator(mode="after")
    def _one_customer(self):
        if (self.customer_id is None) == (self.new_customer is None):
            raise ValueError("Send either customer_id or new_customer.")
        return self


class Sale(BaseModel):
    order_id: int
    invoice_id: int
    order_date: date
    due_date: date
    branch: BranchRef
    customer: str
    total: float
    units: int
    # paid, or pending until the customer pays.
    invoice_status: str
    recorded_by: str
    recorded_at: datetime
    cancelled: bool
    # Of the total, given back so far.
    refunded: float


class SalesPage(BaseModel):
    sales: list[Sale]
    total: int


class SoldItem(BaseModel):
    product_id: int
    name: str
    unit_price: float
    quantity: int
    # For all of them, after the discount.
    charged: float
    returned: int


class SaleRefund(BaseModel):
    order_id: int
    day: date
    amount: float
    units: int
    reason: str
    restocked: bool
    refunded_by: str


class SaleDetail(BaseModel):
    sale: Sale
    items: list[SoldItem]
    refunds: list[SaleRefund]
    paid: float
    # How they paid, which is how a refund goes back.
    payment_method: str | None
    cancelled_by: str
    cancel_reason: str | None
    # What the caller may do with it now.
    can_cancel: bool
    can_refund: bool


class CancelSaleRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


class ReturnedItemRequest(BaseModel):
    product_id: int
    quantity: int = Field(ge=1, le=10_000)


class RefundSaleRequest(BaseModel):
    # Made by the client for each refund: sending it again refunds nothing more.
    request_id: UUID
    items: list[ReturnedItemRequest] = Field(min_length=1, max_length=50)
    # False for goods that can't be sold again.
    restock: bool
    reason: str = Field(min_length=3, max_length=200)
    # The amount the person saw. A different one is refused.
    expected_amount: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
