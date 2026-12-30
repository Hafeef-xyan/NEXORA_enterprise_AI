"""Recording a sale, for the sales team.

One sale writes everything the ERP's own sales do, in one transaction:
the order and its items, the stock that leaves the branch's warehouse,
the invoice, the payment if the customer paid, and the matching journal
entries. Either all of it is saved or none of it.

The server decides the money: prices and costs come from the products
table, never from the request. The request says which total the seller
saw, and a different one is refused, so a price that changed while the
form was open can't slip through.

The AI has no way in here: its tools only read.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text

from app.auth.branch_access import branch_refs
from app.auth.context import UserContext
from app.auth.departures import today
from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.models import RecordedSale
from app.services import audit_service
from app.services.employee_service import clean_email

PAYMENT_METHODS = ("cash", "UPI", "card", "debit_card", "net_banking", "bank_transfer")
INVOICE_DUE_DAYS = 30
MAX_ITEMS = 50
MAX_QUANTITY = 10_000
# How far back a sale may be dated.
BACKDATE_DAYS = 31

_PAISE = Decimal("0.01")
_PHONE = re.compile(r"\+?[0-9][0-9 ()-]{6,22}")
# chart_of_accounts and journals, by code.
_CASH, _RECEIVABLE, _STOCK, _REVENUE, _COST = "1000", "1100", "1200", "4000", "5000"
_SALES_JOURNAL, _CASH_JOURNAL = "J001", "J003"


class SaleConflictError(ValueError):
    """Prices, stock or customers aren't what the seller saw."""


@dataclass(frozen=True)
class Item:
    product_id: int
    quantity: int
    discount_percent: Decimal = Decimal(0)


@dataclass(frozen=True)
class NewCustomer:
    name: str
    phone: str
    email: str
    address: str


@dataclass(frozen=True)
class Customer:
    id: int
    name: str
    phone: str
    email: str


@dataclass(frozen=True)
class Product:
    id: int
    name: str
    sku: str
    price: Decimal
    in_stock: int


@dataclass(frozen=True)
class Options:
    branches: list[tuple[int, str]]
    today: date
    earliest: date
    # The newest order in the data: the briefing and alerts follow it.
    latest_sale: date | None


@dataclass(frozen=True)
class Sale:
    order_id: int
    invoice_id: int
    order_date: date
    due_date: date
    branch_id: int
    branch: str
    customer: str
    total: Decimal
    units: int
    invoice_status: str
    recorded_by: str
    recorded_at: datetime
    cancelled: bool
    refunded: Decimal


# --- Reading ----------------------------------------------------------------


def _like(query: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", query.strip()) + "%"


def _latest(db: Any) -> date | None:
    return db.execute(
        text(
            "SELECT max(order_date) FROM sales_orders WHERE status NOT IN ('cancelled', 'returned')"
        )
    ).scalar()


def _earliest(day: date, latest: date | None) -> date:
    return min(day, latest or day) - timedelta(days=BACKDATE_DAYS)


def options(actor: UserContext) -> Options:
    with SessionLocal() as db:
        day, latest = today(db), _latest(db)
        return Options(
            branches=branch_refs(db, actor.branch_scope),
            today=day,
            earliest=_earliest(day, latest),
            latest_sale=latest,
        )


def find_customers(query: str, limit: int = 10) -> list[Customer]:
    with SessionLocal() as db:
        rows = db.execute(
            text(
                "SELECT id, name, phone, email FROM customers"
                " WHERE name ILIKE :q ESCAPE '\\' OR email ILIKE :q ESCAPE '\\'"
                " OR phone ILIKE :q ESCAPE '\\'"
                " ORDER BY name, id LIMIT :limit"
            ),
            {"q": _like(query), "limit": limit},
        ).all()
    return [Customer(int(r.id), r.name, r.phone, r.email) for r in rows]


def find_products(
    actor: UserContext, branch_id: int, query: str = "", limit: int = 20
) -> list[Product]:
    """Products by name or SKU, with what this branch has of each."""

    _branch_allowed(actor, branch_id)
    with SessionLocal() as db:
        rows = db.execute(
            text(
                # The most one warehouse has: an item leaves from one place.
                "SELECT p.id, p.name, p.sku, p.price,"
                " COALESCE((SELECT max(s.quantity) FROM inventory_stocks s"
                "  JOIN warehouses w ON w.id = s.warehouse_id"
                "  WHERE s.product_id = p.id AND w.branch_id = :branch_id), 0) AS in_stock"
                " FROM products p"
                " WHERE p.name ILIKE :q ESCAPE '\\' OR p.sku ILIKE :q ESCAPE '\\'"
                " ORDER BY p.name, p.id LIMIT :limit"
            ),
            {"branch_id": branch_id, "q": _like(query), "limit": limit},
        ).all()
    return [Product(int(r.id), r.name, r.sku, r.price, max(0, int(r.in_stock))) for r in rows]


_SELECT = """
    SELECT so.id AS order_id, i.id AS invoice_id, so.order_date, i.due_date,
           b.id AS branch_id, b.name AS branch, c.name AS customer,
           so.total_amount AS total, i.status AS invoice_status,
           (SELECT sum(quantity) FROM sales_order_items WHERE sales_order_id = so.id) AS units,
           COALESCE(u.username, '') AS recorded_by, r.recorded_at,
           r.cancelled_at IS NOT NULL AS cancelled,
           (SELECT -COALESCE(sum(back.total_amount), 0) FROM app_sale_refunds f
            JOIN sales_orders back ON back.id = f.return_order_id
            WHERE f.sales_order_id = so.id) AS refunded
    FROM app_recorded_sales r
    JOIN sales_orders so ON so.id = r.sales_order_id
    JOIN invoices i ON i.sales_order_id = so.id
    JOIN branches b ON b.id = so.branch_id
    JOIN customers c ON c.id = so.customer_id
    LEFT JOIN users u ON u.id = r.recorded_by
"""


def _sale(row: Any) -> Sale:
    return Sale(
        order_id=int(row.order_id),
        invoice_id=int(row.invoice_id),
        order_date=row.order_date,
        due_date=row.due_date,
        branch_id=int(row.branch_id),
        branch=row.branch,
        customer=row.customer,
        total=row.total,
        units=int(row.units),
        invoice_status=row.invoice_status,
        recorded_by=row.recorded_by,
        recorded_at=row.recorded_at,
        cancelled=row.cancelled,
        refunded=row.refunded,
    )


def list_sales(actor: UserContext, limit: int = 50, offset: int = 0) -> tuple[list[Sale], int]:
    """Sales recorded in NEXORA for the caller's branches, newest first."""

    scope_sql, params = actor.branch_scope.sql_filter("so.branch_id")
    with SessionLocal() as db:
        total = db.execute(
            text(
                "SELECT count(*) FROM app_recorded_sales r"
                f" JOIN sales_orders so ON so.id = r.sales_order_id WHERE {scope_sql}"
            ),
            params,
        ).scalar()
        rows = db.execute(
            text(
                f"{_SELECT} WHERE {scope_sql}"
                " ORDER BY r.recorded_at DESC, so.id DESC LIMIT :limit OFFSET :offset"
            ),
            {**params, "limit": limit, "offset": offset},
        ).all()
    return [_sale(row) for row in rows], int(total or 0)


# --- Checks -----------------------------------------------------------------


def _branch_allowed(actor: UserContext, branch_id: int) -> None:
    if not actor.branch_scope.allows(branch_id):
        raise ValueError("Choose a branch you can access.")


def _check_items(items: Sequence[Item]) -> None:
    if not items:
        raise ValueError("Add at least one product.")
    if len(items) > MAX_ITEMS:
        raise ValueError(f"A sale can have at most {MAX_ITEMS} products.")
    if len({item.product_id for item in items}) != len(items):
        raise ValueError("A product is listed twice. Change its quantity instead.")
    cap = settings.SALE_MAX_DISCOUNT_PERCENT
    for item in items:
        if not 1 <= item.quantity <= MAX_QUANTITY:
            raise ValueError(f"Quantities go from 1 to {MAX_QUANTITY}.")
        if not 0 <= item.discount_percent <= cap:
            raise ValueError(f"The discount can be at most {cap}%.")


def _add_customer(db: Any, new: NewCustomer) -> int:
    name, address = " ".join(new.name.split()), " ".join(new.address.split())
    phone, email = new.phone.strip(), clean_email(new.email)
    if not name or len(name) > 120:
        raise ValueError("Enter the customer's name, at most 120 characters.")
    if not _PHONE.fullmatch(phone):
        raise ValueError("Enter a valid phone number.")
    if not address or len(address) > 36:
        raise ValueError("Enter an address of at most 36 characters.")
    if db.execute(
        text("SELECT EXISTS (SELECT 1 FROM customers WHERE lower(email) = lower(:e))"),
        {"e": email},
    ).scalar():
        raise SaleConflictError("There is already a customer with this email. Search for them.")
    return int(
        db.execute(
            text(
                "INSERT INTO customers (name, phone, email, address)"
                " VALUES (:name, :phone, :email, :address) RETURNING id"
            ),
            {"name": name, "phone": phone, "email": email, "address": address},
        ).scalar_one()
    )


def _take_stock(db: Any, branch_id: int, items: Sequence[Item], names: dict[int, str]) -> dict:
    """{product id: the warehouse it leaves from}, with the stock reduced."""

    rows = db.execute(
        text(
            "SELECT s.id, s.product_id, s.warehouse_id, s.quantity FROM inventory_stocks s"
            " JOIN warehouses w ON w.id = s.warehouse_id"
            " WHERE w.branch_id = :branch_id AND s.product_id = ANY(:products)"
            # Always in this order, so two sales can't wait for each other.
            " ORDER BY s.id FOR UPDATE OF s"
        ),
        {"branch_id": branch_id, "products": [item.product_id for item in items]},
    ).all()
    taken = {}
    for item in items:
        shelves = [row for row in rows if row.product_id == item.product_id]
        shelf = next((row for row in shelves if row.quantity >= item.quantity), None)
        if shelf is None:
            left = max(0, int(max((row.quantity for row in shelves), default=0)))
            raise SaleConflictError(
                f"Not enough stock of {names[item.product_id]}: this branch has {left}."
            )
        db.execute(
            text("UPDATE inventory_stocks SET quantity = quantity - :q WHERE id = :id"),
            {"q": item.quantity, "id": shelf.id},
        )
        taken[item.product_id] = shelf.warehouse_id
    return taken


class _Books:
    """Posts balanced journal entries."""

    def __init__(self, db: Any) -> None:
        self.db = db
        self.accounts = self._by_code(
            "chart_of_accounts", (_CASH, _RECEIVABLE, _STOCK, _REVENUE, _COST)
        )
        self.journals = self._by_code("journals", (_SALES_JOURNAL, _CASH_JOURNAL))

    def _by_code(self, table: str, codes: tuple[str, ...]) -> dict[str, int]:
        rows = self.db.execute(
            text(f"SELECT code, id FROM {table} WHERE code = ANY(:codes)"),
            {"codes": list(codes)},
        ).all()
        found = {row.code: int(row.id) for row in rows}
        if missing := sorted(set(codes) - found.keys()):
            raise RuntimeError(f"{table} has no {', '.join(missing)}")
        return found

    def post(
        self, journal: str, day: date, description: str, debit: str, credit: str, amount: Decimal
    ) -> None:
        entry_id = self.db.execute(
            text("SELECT nextval(pg_get_serial_sequence('journal_entries', 'id'))")
        ).scalar_one()
        self.db.execute(
            text(
                "INSERT INTO journal_entries (id, description, entry_date, journal_id, reference)"
                " VALUES (:id, :description, :day, :journal, :reference)"
            ),
            {
                "id": entry_id,
                "description": description,
                "day": day,
                "journal": self.journals[journal],
                "reference": f"JE{entry_id:07d}",
            },
        )
        zero = Decimal(0)
        self.db.execute(
            text(
                "INSERT INTO journal_items (account_id, debit, credit, journal_entry_id)"
                " VALUES (:account, :debit, :credit, :entry)"
            ),
            [
                {
                    "account": self.accounts[debit],
                    "debit": amount,
                    "credit": zero,
                    "entry": entry_id,
                },
                {
                    "account": self.accounts[credit],
                    "debit": zero,
                    "credit": amount,
                    "entry": entry_id,
                },
            ],
        )


# --- Recording --------------------------------------------------------------


def record_sale(
    actor: UserContext,
    *,
    request_id: UUID,
    branch_id: int,
    customer: int | NewCustomer,
    items: Sequence[Item],
    sale_date: date,
    payment_method: str | None,
    expected_total: Decimal,
    ip_address: str | None = None,
) -> Sale:
    """Record a sale handed over to the customer.

    payment_method None leaves the invoice open, due in 30 days.
    request_id names this one sale: sending it again (a double click, a
    lost reply) returns the sale already recorded.
    """

    _branch_allowed(actor, branch_id)
    _check_items(items)
    if payment_method is not None and payment_method not in PAYMENT_METHODS:
        raise ValueError("Choose how the customer paid.")

    with SessionLocal() as db:
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"sale:{request_id}"},
        )
        again = db.execute(
            text(f"{_SELECT} WHERE r.request_id = :id AND r.recorded_by = :by"),
            {"id": request_id, "by": int(actor.user_id)},
        ).first()
        if again is not None:
            return _sale(again)

        day = today(db)
        if not _earliest(day, _latest(db)) <= sale_date <= day:
            raise ValueError("Check the sale date: it can't be in the future or that long ago.")

        products = {
            int(row.id): row
            for row in db.execute(
                # Shared lock: the price stays as read until this commits.
                text("SELECT id, name, price, cost FROM products WHERE id = ANY(:ids) FOR SHARE"),
                {"ids": [item.product_id for item in items]},
            )
        }
        if len(products) != len(items):
            raise ValueError("One of these products no longer exists.")

        lines = []
        total = cost = Decimal(0)
        for item in items:
            product = products[item.product_id]
            full = product.price * item.quantity
            discount = (full * item.discount_percent / 100).quantize(_PAISE, ROUND_HALF_UP)
            total += full - discount
            cost += product.cost * item.quantity
            lines.append(
                {
                    "product": item.product_id,
                    "quantity": item.quantity,
                    "price": product.price,
                    "discount": discount,
                }
            )
        if total != expected_total:
            raise SaleConflictError("A price has changed. Check the new total, then try again.")

        warehouses = _take_stock(db, branch_id, items, {i: p.name for i, p in products.items()})
        customer_id = _add_customer(db, customer) if isinstance(customer, NewCustomer) else customer
        if not db.execute(
            text("SELECT EXISTS (SELECT 1 FROM customers WHERE id = :id)"), {"id": customer_id}
        ).scalar():
            raise ValueError("Choose a customer.")

        order_id = db.execute(
            text(
                "INSERT INTO sales_orders (branch_id, customer_id, order_date, status,"
                " total_amount) VALUES (:branch, :customer, :day, 'completed', :total)"
                " RETURNING id"
            ),
            {"branch": branch_id, "customer": customer_id, "day": sale_date, "total": total},
        ).scalar_one()
        db.execute(
            text(
                "INSERT INTO sales_order_items (sales_order_id, product_id, quantity,"
                " unit_price, discount) VALUES (:order, :product, :quantity, :price, :discount)"
            ),
            [{**line, "order": order_id} for line in lines],
        )
        clock = datetime.now(ZoneInfo(settings.BUSINESS_TIMEZONE)).time().replace(microsecond=0)
        db.execute(
            text(
                "INSERT INTO inventory_transactions (product_id, quantity, transaction_date,"
                " transaction_type, warehouse_id)"
                " VALUES (:product, :quantity, :at, 'sale_dispatch', :warehouse)"
            ),
            [
                {
                    "product": item.product_id,
                    "quantity": item.quantity,
                    "at": datetime.combine(sale_date, clock),
                    "warehouse": warehouses[item.product_id],
                }
                for item in items
            ],
        )
        invoice_id = db.execute(
            text(
                "INSERT INTO invoices (customer_id, sales_order_id, invoice_date, due_date,"
                " status, total_amount)"
                " VALUES (:customer, :order, :day, :due, :status, :total) RETURNING id"
            ),
            {
                "customer": customer_id,
                "order": order_id,
                "day": sale_date,
                "due": sale_date + timedelta(days=INVOICE_DUE_DAYS),
                "status": "paid" if payment_method else "pending",
                "total": total,
            },
        ).scalar_one()

        books = _Books(db)
        sold = f"Sales invoice {invoice_id} for order {order_id}"
        books.post(_SALES_JOURNAL, sale_date, sold, _RECEIVABLE, _REVENUE, total)
        books.post(
            _SALES_JOURNAL,
            sale_date,
            f"Cost of goods sold for order {order_id}",
            _COST,
            _STOCK,
            cost,
        )
        if payment_method:
            db.execute(
                text(
                    "INSERT INTO payments (account_id, amount, invoice_id, payment_date,"
                    " payment_method) VALUES (:account, :amount, :invoice, :day, :method)"
                ),
                {
                    "account": books.accounts[_CASH],
                    "amount": total,
                    "invoice": invoice_id,
                    "day": sale_date,
                    "method": payment_method,
                },
            )
            books.post(
                _CASH_JOURNAL,
                sale_date,
                f"Customer payment for invoice {invoice_id}",
                _CASH,
                _RECEIVABLE,
                total,
            )

        db.add(
            RecordedSale(
                sales_order_id=order_id,
                request_id=request_id,
                recorded_by=int(actor.user_id),
                recorded_at=datetime.now(UTC),
            )
        )
        db.flush()
        sale = _sale(db.execute(text(f"{_SELECT} WHERE so.id = :id"), {"id": order_id}).one())
        db.commit()

    audit_service.record_event(
        action="sale_recorded",
        status=audit_service.SUCCESS,
        user=actor,
        resource=f"order:{sale.order_id}",
        detail={
            "branch": sale.branch,
            "total": str(sale.total),
            "discount": str(sum(line["discount"] for line in lines)),
            "date": sale_date.isoformat(),
            "paid": payment_method or "no",
        },
        ip_address=ip_address,
    )
    return sale
