"""Recording and cancelling sales (sales:record) and refunding them
(sales:refund), limited to the caller's branches."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.deps import client_ip, require_permission
from app.api.schemas.auth import BranchRef
from app.api.schemas.sales import (
    CancelSaleRequest,
    RecordSaleRequest,
    RefundSaleRequest,
    Sale,
    SaleCustomer,
    SaleDetail,
    SaleOptions,
    SaleProduct,
    SaleRefund,
    SalesPage,
    SoldItem,
)
from app.auth.context import UserContext
from app.auth.rbac import SALES_RECORD, SALES_REFUND
from app.core.config import settings
from app.services import sale_entry_service as service
from app.services import sale_reversal_service as reversal

router = APIRouter(prefix="/sales", tags=["Sales"])

record_sales = require_permission(SALES_RECORD)
refund_sales = require_permission(SALES_REFUND)
see_sales = require_permission(SALES_RECORD, or_permission=SALES_REFUND)


def _sale(sale: service.Sale) -> Sale:
    return Sale(
        order_id=sale.order_id,
        invoice_id=sale.invoice_id,
        order_date=sale.order_date,
        due_date=sale.due_date,
        branch=BranchRef(id=sale.branch_id, name=sale.branch),
        customer=sale.customer,
        total=float(sale.total),
        units=sale.units,
        invoice_status=sale.invoice_status,
        recorded_by=sale.recorded_by,
        recorded_at=sale.recorded_at,
        cancelled=sale.cancelled,
        refunded=float(sale.refunded),
    )


def _detail(found: reversal.SaleDetail) -> SaleDetail:
    return SaleDetail(
        sale=_sale(found.sale),
        items=[SoldItem(**vars(item)) for item in found.items],
        refunds=[SaleRefund(**vars(refund)) for refund in found.refunds],
        paid=float(found.paid),
        payment_method=found.payment_method,
        cancelled_by=found.cancelled_by,
        cancel_reason=found.cancel_reason,
        can_cancel=found.can_cancel,
        can_refund=found.can_refund,
    )


@router.get("", response_model=SalesPage)
def list_sales(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    actor: UserContext = Depends(see_sales),
):
    """Sales recorded in NEXORA, newest first."""

    sales, total = service.list_sales(actor, limit, offset)
    return SalesPage(sales=[_sale(sale) for sale in sales], total=total)


@router.get("/options", response_model=SaleOptions)
def sale_options(actor: UserContext = Depends(record_sales)):
    found = service.options(actor)
    return SaleOptions(
        branches=[BranchRef(id=i, name=n) for i, n in found.branches],
        today=found.today,
        earliest_date=found.earliest,
        latest_sale=found.latest_sale,
        max_discount_percent=float(settings.SALE_MAX_DISCOUNT_PERCENT),
    )


@router.get("/customers", response_model=list[SaleCustomer])
def find_customers(
    q: str = Query(min_length=2, max_length=120), actor: UserContext = Depends(record_sales)
):
    return [SaleCustomer(**vars(customer)) for customer in service.find_customers(q)]


@router.get("/products", response_model=list[SaleProduct])
def find_products(
    branch_id: int,
    q: str = Query(default="", max_length=120),
    actor: UserContext = Depends(record_sales),
):
    try:
        found = service.find_products(actor, branch_id, q)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return [
        SaleProduct(id=p.id, name=p.name, sku=p.sku, price=float(p.price), in_stock=p.in_stock)
        for p in found
    ]


@router.post("", response_model=Sale, status_code=status.HTTP_201_CREATED)
def record_sale(
    body: RecordSaleRequest, request: Request, actor: UserContext = Depends(record_sales)
):
    """Record a sale: order, stock, invoice, payment and accounts, together."""

    customer = (
        service.NewCustomer(**body.new_customer.model_dump())
        if body.new_customer is not None
        else body.customer_id
    )
    assert customer is not None  # noqa: S101 (the schema checked)
    try:
        return _sale(
            service.record_sale(
                actor,
                request_id=body.request_id,
                branch_id=body.branch_id,
                customer=customer,
                items=[
                    service.Item(item.product_id, item.quantity, item.discount_percent)
                    for item in body.items
                ],
                sale_date=body.sale_date,
                payment_method=body.payment_method,
                expected_total=body.expected_total,
                ip_address=client_ip(request),
            )
        )
    except service.SaleConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/{order_id}", response_model=SaleDetail)
def get_sale(order_id: int, actor: UserContext = Depends(see_sales)):
    """One recorded sale: its products, refunds, and what the caller may do."""

    try:
        return _detail(reversal.get_sale(actor, order_id))
    except reversal.SaleNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/{order_id}/cancel", response_model=SaleDetail)
def cancel_sale(
    order_id: int,
    body: CancelSaleRequest,
    request: Request,
    actor: UserContext = Depends(record_sales),
):
    """Cancel a sale recorded by mistake, on the same day."""

    try:
        return _detail(
            reversal.cancel_sale(actor, order_id, reason=body.reason, ip_address=client_ip(request))
        )
    except reversal.SaleNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except service.SaleConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/{order_id}/refunds", response_model=SaleDetail)
def refund_sale(
    order_id: int,
    body: RefundSaleRequest,
    request: Request,
    actor: UserContext = Depends(refund_sales),
):
    """Refund goods the customer returned, all of them or some."""

    try:
        return _detail(
            reversal.refund_sale(
                actor,
                order_id,
                request_id=body.request_id,
                items=[reversal.ReturnedItem(i.product_id, i.quantity) for i in body.items],
                restock=body.restock,
                reason=body.reason,
                expected_amount=body.expected_amount,
                ip_address=client_ip(request),
            )
        )
    except reversal.SaleNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except service.SaleConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
