"""Undoing a recorded sale: cancelling it, or refunding goods that came back.

Cancelling is for a sale entered by mistake. The sales team does it, only
on the day the sale was recorded, and it takes the sale out of every
figure: the order and invoice become cancelled, and the stock, payment
and journal entries are reversed on their own dates.

A refund is for goods a customer returns later, all of them or some.
Finance does it, never for a sale they recorded themselves (Refunds SOP).
The sale stays as it was, and the refund is recorded beside it, dated
today: a 'returned' order with negative quantities, and a credit note.
What the customer still owes is lowered first; the rest goes back by the
method they paid with.

Each runs in one transaction, with the sale locked: all of it or nothing.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.auth.context import UserContext
from app.auth.departures import today
from app.auth.rbac import SALES_RECORD, SALES_REFUND
from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.models import RecordedSale, SaleRefund
from app.services import audit_service
from app.services.sale_entry_service import (
    _CASH,
    _CASH_JOURNAL,
    _COST,
    _PAISE,
    _RECEIVABLE,
    _REVENUE,
    _SALES_JOURNAL,
    _SELECT,
    _STOCK,
    Sale,
    SaleConflictError,
    _Books,
    _sale,
)

MAX_REASON = 200
# payments.payment_method of an amount taken off an unpaid invoice: no
# money moved.
CREDIT = "credit_note"


class SaleNotFoundError(LookupError):
    """No such sale recorded in NEXORA, in the caller's branches."""


@dataclass(frozen=True)
class SoldItem:
    product_id: int
    name: str
    unit_price: Decimal
    quantity: int
    # What was charged for all of them, after the discount.
    charged: Decimal
    returned: int


@dataclass(frozen=True)
class Refund:
    order_id: int
    day: date
    amount: Decimal
    units: int
    reason: str
    restocked: bool
    refunded_by: str


@dataclass(frozen=True)
class SaleDetail:
    sale: Sale
    items: list[SoldItem]
    refunds: list[Refund]
    paid: Decimal
    payment_method: str | None
    cancelled_by: str
    cancel_reason: str | None
    # What the caller may do with it now.
    can_cancel: bool
    can_refund: bool


@dataclass(frozen=True)
class ReturnedItem:
    product_id: int
    quantity: int


def refund_amount(item: SoldItem, quantity: int) -> Decimal:
    """What `quantity` more of an item are worth.

    Worked out from the running total, so refunding a line in parts
    returns exactly what was charged for it, to the paisa.
    """

    def share(units: int) -> Decimal:
        return (item.charged * units / item.quantity).quantize(_PAISE, ROUND_HALF_UP)

    return share(item.returned + quantity) - share(item.returned)


# --- Reading ----------------------------------------------------------------


def _load(db: Any, actor: UserContext, order_id: int, *, lock: bool = False) -> SaleDetail:
    record = db.get(RecordedSale, order_id, with_for_update=lock)
    row = db.execute(text(f"{_SELECT} WHERE so.id = :id"), {"id": order_id}).first()
    if record is None or row is None or not actor.branch_scope.allows(int(row.branch_id)):
        raise SaleNotFoundError(f"There is no sale {order_id} here.")
    sale = _sale(row)

    items = [
        SoldItem(
            product_id=int(r.product_id),
            name=r.name,
            unit_price=r.unit_price,
            quantity=int(r.quantity),
            charged=r.quantity * r.unit_price - r.discount,
            returned=int(r.returned),
        )
        for r in db.execute(
            text(
                "SELECT i.product_id, p.name, i.unit_price, i.quantity, i.discount,"
                " COALESCE((SELECT -sum(back.quantity) FROM app_sale_refunds r"
                "  JOIN sales_order_items back ON back.sales_order_id = r.return_order_id"
                "  WHERE r.sales_order_id = i.sales_order_id"
                "  AND back.product_id = i.product_id), 0) AS returned"
                " FROM sales_order_items i JOIN products p ON p.id = i.product_id"
                " WHERE i.sales_order_id = :id ORDER BY i.id"
            ),
            {"id": order_id},
        )
    ]
    refunds = [
        Refund(
            order_id=int(r.return_order_id),
            day=r.order_date,
            amount=-r.total_amount,
            units=int(r.units),
            reason=r.reason,
            restocked=r.restocked,
            refunded_by=r.username,
        )
        for r in db.execute(
            text(
                "SELECT r.return_order_id, so.order_date, so.total_amount, r.reason,"
                " r.restocked, COALESCE(u.username, '') AS username,"
                " (SELECT -sum(quantity) FROM sales_order_items"
                "  WHERE sales_order_id = so.id) AS units"
                " FROM app_sale_refunds r JOIN sales_orders so ON so.id = r.return_order_id"
                " LEFT JOIN users u ON u.id = r.refunded_by"
                " WHERE r.sales_order_id = :id ORDER BY r.return_order_id"
            ),
            {"id": order_id},
        )
    ]
    payment = db.execute(
        text(
            "SELECT COALESCE(sum(amount), 0) AS paid,"
            " (array_agg(payment_method ORDER BY id)"
            "  FILTER (WHERE payment_method <> :credit AND amount > 0))[1] AS method"
            " FROM payments WHERE invoice_id = :invoice"
        ),
        {"invoice": sale.invoice_id, "credit": CREDIT},
    ).one()
    canceller = db.execute(
        text("SELECT username FROM users WHERE id = :id"), {"id": record.cancelled_by}
    ).scalar()

    open_sale = record.cancelled_at is None
    recorded_day = record.recorded_at.astimezone(ZoneInfo(settings.BUSINESS_TIMEZONE)).date()
    return SaleDetail(
        sale=sale,
        items=items,
        refunds=refunds,
        paid=payment.paid,
        payment_method=payment.method,
        cancelled_by=canceller or "",
        cancel_reason=record.cancel_reason,
        can_cancel=(
            actor.has(SALES_RECORD) and open_sale and not refunds and recorded_day == today(db)
        ),
        can_refund=(
            actor.has(SALES_REFUND)
            and open_sale
            and record.recorded_by != int(actor.user_id)
            and any(item.returned < item.quantity for item in items)
        ),
    )


def get_sale(actor: UserContext, order_id: int) -> SaleDetail:
    with SessionLocal() as db:
        return _load(db, actor, order_id)


# --- Changing ---------------------------------------------------------------


def _reason(value: str) -> str:
    reason = " ".join(value.split())
    if not 3 <= len(reason) <= MAX_REASON:
        raise ValueError(f"Give a reason, from 3 to {MAX_REASON} characters.")
    return reason


def _return_stock(db: Any, branch_id: int, items: Sequence[ReturnedItem], at: datetime) -> None:
    """Put goods back on the branch's shelves."""

    for item in sorted(items, key=lambda i: i.product_id):
        shelf = db.execute(
            text(
                "SELECT s.id, s.warehouse_id FROM inventory_stocks s"
                " JOIN warehouses w ON w.id = s.warehouse_id"
                " WHERE w.branch_id = :branch AND s.product_id = :product"
                " ORDER BY s.id LIMIT 1 FOR UPDATE OF s"
            ),
            {"branch": branch_id, "product": item.product_id},
        ).first()
        if shelf is None:
            raise SaleConflictError("This branch no longer stocks one of these products.")
        db.execute(
            text("UPDATE inventory_stocks SET quantity = quantity + :q WHERE id = :id"),
            {"q": item.quantity, "id": shelf.id},
        )
        db.execute(
            text(
                "INSERT INTO inventory_transactions (product_id, quantity, transaction_date,"
                " transaction_type, warehouse_id)"
                " VALUES (:product, :quantity, :at, 'sale_return', :warehouse)"
            ),
            {
                "product": item.product_id,
                "quantity": item.quantity,
                "at": at,
                "warehouse": shelf.warehouse_id,
            },
        )


def _pay(db: Any, account: int, invoice: int, day: date, method: str, amount: Decimal) -> None:
    db.execute(
        text(
            "INSERT INTO payments (account_id, amount, invoice_id, payment_date, payment_method)"
            " VALUES (:account, :amount, :invoice, :day, :method)"
        ),
        {"account": account, "amount": amount, "invoice": invoice, "day": day, "method": method},
    )


def _clock() -> Any:
    return datetime.now(ZoneInfo(settings.BUSINESS_TIMEZONE)).time().replace(microsecond=0)


def cancel_sale(
    actor: UserContext, order_id: int, *, reason: str, ip_address: str | None = None
) -> SaleDetail:
    """Take back a sale recorded by mistake today. Cancelling twice changes nothing more."""

    reason = _reason(reason)
    with SessionLocal() as db:
        before = _load(db, actor, order_id, lock=True)
        if before.sale.cancelled:
            return before
        if before.refunds:
            raise SaleConflictError("Part of this sale was refunded, so it can't be cancelled.")
        if not before.can_cancel:
            raise SaleConflictError(
                "A sale can be cancelled only on the day it was recorded."
                " After that, Finance can refund it."
            )
        sale = before.sale
        books = _Books(db)

        db.execute(
            text("UPDATE sales_orders SET status = 'cancelled' WHERE id = :id"), {"id": order_id}
        )
        db.execute(
            text("UPDATE invoices SET status = 'cancelled' WHERE id = :id"),
            {"id": sale.invoice_id},
        )
        _return_stock(
            db,
            sale.branch_id,
            [ReturnedItem(item.product_id, item.quantity) for item in before.items],
            datetime.combine(sale.order_date, _clock()),
        )
        # The cost as it was posted: a product's cost may have changed since.
        cost = db.execute(
            text(
                "SELECT sum(i.debit) FROM journal_items i"
                " JOIN journal_entries e ON e.id = i.journal_entry_id"
                " WHERE e.description = :d"
            ),
            {"d": f"Cost of goods sold for order {order_id}"},
        ).scalar_one()
        undone = f"Cancelled order {order_id}"
        books.post(_SALES_JOURNAL, sale.order_date, undone, _REVENUE, _RECEIVABLE, sale.total)
        books.post(_SALES_JOURNAL, sale.order_date, f"{undone}: cost", _STOCK, _COST, cost)
        for paid in db.execute(
            text("SELECT amount, payment_date, payment_method FROM payments WHERE invoice_id = :i"),
            {"i": sale.invoice_id},
        ).all():
            _pay(
                db,
                books.accounts[_CASH],
                sale.invoice_id,
                paid.payment_date,
                paid.payment_method,
                -paid.amount,
            )
            books.post(
                _CASH_JOURNAL,
                paid.payment_date,
                f"{undone}: payment returned",
                _RECEIVABLE,
                _CASH,
                paid.amount,
            )
        record = db.get_one(RecordedSale, order_id)
        record.cancelled_at = datetime.now(UTC)
        record.cancelled_by = int(actor.user_id)
        record.cancel_reason = reason
        db.flush()
        after = _load(db, actor, order_id)
        db.commit()

    audit_service.record_event(
        action="sale_cancelled",
        status=audit_service.SUCCESS,
        user=actor,
        resource=f"order:{order_id}",
        detail={
            "branch": sale.branch,
            "total": str(sale.total),
            "recorded_by": sale.recorded_by,
            "money_returned": str(before.paid),
            "reason": reason,
        },
        ip_address=ip_address,
    )
    return after


def refund_sale(
    actor: UserContext,
    order_id: int,
    *,
    request_id: UUID,
    items: Sequence[ReturnedItem],
    restock: bool,
    reason: str,
    expected_amount: Decimal,
    ip_address: str | None = None,
) -> SaleDetail:
    """Refund goods the customer returned.

    restock False is for goods that can't be sold again: their cost stays
    a cost. request_id names this one refund: sent again, it returns the
    sale as it is.
    """

    reason = _reason(reason)
    if not items or len({item.product_id for item in items}) != len(items):
        raise ValueError("Choose what came back, each product once.")

    with SessionLocal() as db:
        # Locked first, so a double click waits here and then finds the refund.
        before = _load(db, actor, order_id, lock=True)
        again = db.execute(
            text("SELECT sales_order_id FROM app_sale_refunds WHERE request_id = :id"),
            {"id": request_id},
        ).scalar()
        if again == order_id:
            return before
        if again is not None:
            raise ValueError("This refund was already used for another sale.")
        if before.sale.cancelled:
            raise SaleConflictError("This sale was cancelled, so there is nothing to refund.")
        sold = {item.product_id: item for item in before.items}
        if any(item.returned < item.quantity for item in before.items) and not before.can_refund:
            raise SaleConflictError(
                "You recorded this sale, so someone else in Finance has to refund it."
            )

        lines = []
        amount = Decimal(0)
        for item in items:
            line = sold.get(item.product_id)
            if line is None:
                raise ValueError("One of these products isn't in this sale.")
            left = line.quantity - line.returned
            if not 1 <= item.quantity <= left:
                raise SaleConflictError(f"{line.name}: {left} can still be returned.")
            worth = refund_amount(line, item.quantity)
            amount += worth
            lines.append(
                {
                    "product": item.product_id,
                    "quantity": -item.quantity,
                    "price": line.unit_price,
                    # Makes quantity * price - discount exactly the refund.
                    "discount": worth - line.unit_price * item.quantity,
                }
            )
        if amount != expected_amount:
            raise SaleConflictError("The sale has changed. Check the new amount, then try again.")

        sale, day = before.sale, today(db)
        return_id = db.execute(
            text(
                "INSERT INTO sales_orders (branch_id, customer_id, order_date, status,"
                " total_amount) SELECT branch_id, customer_id, :day, 'returned', :total"
                " FROM sales_orders WHERE id = :id RETURNING id"
            ),
            {"day": day, "total": -amount, "id": order_id},
        ).scalar_one()
        db.execute(
            text(
                "INSERT INTO sales_order_items (sales_order_id, product_id, quantity,"
                " unit_price, discount) VALUES (:order, :product, :quantity, :price, :discount)"
            ),
            [{**line, "order": return_id} for line in lines],
        )
        note_id = db.execute(
            text(
                "INSERT INTO invoices (customer_id, sales_order_id, invoice_date, due_date,"
                " status, total_amount) SELECT customer_id, id, :day, :day, 'paid', total_amount"
                " FROM sales_orders WHERE id = :id RETURNING id"
            ),
            {"day": day, "id": return_id},
        ).scalar_one()

        books = _Books(db)
        about = f"Credit note {note_id} for order {order_id}"
        books.post(_SALES_JOURNAL, day, about, _REVENUE, _RECEIVABLE, amount)

        # Off what they still owe first, then the rest in money.
        credit = min(amount, max(Decimal(0), sale.total - before.paid))
        money = amount - credit
        if credit:
            account = books.accounts[_RECEIVABLE]
            _pay(db, account, sale.invoice_id, day, CREDIT, credit)
            _pay(db, account, note_id, day, CREDIT, -credit)
            if before.paid + credit >= sale.total:
                db.execute(
                    text("UPDATE invoices SET status = 'paid' WHERE id = :id"),
                    {"id": sale.invoice_id},
                )
        if money:
            method = before.payment_method
            if method is None:
                raise RuntimeError(f"Invoice {sale.invoice_id} is paid, but has no payment")
            _pay(db, books.accounts[_CASH], note_id, day, method, -money)
            books.post(_CASH_JOURNAL, day, f"{about}: refund", _RECEIVABLE, _CASH, money)

        if restock:
            _return_stock(db, sale.branch_id, items, datetime.combine(day, _clock()))
            costs = {
                int(row.id): row.cost
                for row in db.execute(
                    text("SELECT id, cost FROM products WHERE id = ANY(:ids)"),
                    {"ids": [item.product_id for item in items]},
                )
            }
            cost = sum((costs[i.product_id] * i.quantity for i in items), Decimal(0))
            books.post(_SALES_JOURNAL, day, f"{about}: goods back in stock", _STOCK, _COST, cost)

        db.add(
            SaleRefund(
                return_order_id=return_id,
                sales_order_id=order_id,
                request_id=request_id,
                reason=reason,
                restocked=restock,
                refunded_by=int(actor.user_id),
                refunded_at=datetime.now(UTC),
            )
        )
        db.flush()
        after = _load(db, actor, order_id)
        db.commit()

    audit_service.record_event(
        action="sale_refunded",
        status=audit_service.SUCCESS,
        user=actor,
        resource=f"order:{order_id}",
        detail={
            "branch": sale.branch,
            "amount": str(amount),
            "money_returned": str(money),
            "recorded_by": sale.recorded_by,
            "units": sum(item.quantity for item in items),
            "back_in_stock": restock,
            "reason": reason,
        },
        ip_address=ip_address,
    )
    return after
