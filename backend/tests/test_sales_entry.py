"""Recording sales (sales:record): everything a sale touches changes
together, and the server decides the money. Real database; every row
made here is removed and the stock put back."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.auth.branch_access import BranchScope
from app.database.connection import engine
from app.main import API_PREFIX
from app.services import sales_service
from tests.test_accounts import bearer, client  # noqa: F401 (client is a fixture)
from tests.test_employees import ADMIN, HR, SELLER, staff  # noqa: F401 (staff is a fixture)

pytestmark = pytest.mark.db

SALES = f"{API_PREFIX}/sales"
MAIL = "sale.pytest.test"
TABLES = (
    "sales_orders",
    "sales_order_items",
    "invoices",
    "payments",
    "journal_entries",
    "journal_items",
    "inventory_transactions",
)


def _one(sql, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar_one()


@pytest.fixture
def seller(client, staff):  # noqa: F811
    """The seller's headers. Afterwards the ERP tables are as they were."""

    with engine.connect() as conn:
        last = {t: conn.execute(text(f"SELECT max(id) FROM {t}")).scalar() for t in TABLES}
        stock = conn.execute(text("SELECT id, quantity FROM inventory_stocks")).all()
    yield bearer(client, SELLER)
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM app_recorded_sales WHERE sales_order_id > :i"),
            {"i": last["sales_orders"]},
        )
        for table in reversed(TABLES):
            conn.execute(text(f"DELETE FROM {table} WHERE id > :i"), {"i": last[table]})
        conn.execute(text("DELETE FROM customers WHERE email LIKE :m"), {"m": f"%@{MAIL}"})
        conn.execute(
            text("UPDATE inventory_stocks SET quantity = :q WHERE id = :i AND quantity <> :q"),
            [{"i": row.id, "q": row.quantity} for row in stock],
        )


@pytest.fixture
def options(client, seller):  # noqa: F811
    return client.get(f"{SALES}/options", headers=seller).json()


def _products(client, headers, branch_id):  # noqa: F811
    return client.get(f"{SALES}/products", params={"branch_id": branch_id}, headers=headers).json()


def _sale(options, items, total, **changes):
    return {
        "request_id": str(uuid4()),
        "branch_id": options["branches"][0]["id"],
        "customer_id": 1,
        "items": items,
        "sale_date": options["today"],
        "payment_method": "UPI",
        "expected_total": str(total),
        **changes,
    }


def _counts():
    return {t: _one(f"SELECT count(*) FROM {t}") for t in TABLES}


def test_a_sale_updates_everything_together(client, seller, options):  # noqa: F811
    branch = options["branches"][0]["id"]
    first, second = _products(client, seller, branch)[:2]
    before = _counts()
    discount = (Decimal(str(first["price"])) * 2 * Decimal("7.5") / 100).quantize(Decimal("0.01"))
    total = Decimal(str(first["price"])) * 2 - discount + Decimal(str(second["price"]))

    reply = client.post(
        SALES,
        json=_sale(
            options,
            [
                {"product_id": first["id"], "quantity": 2, "discount_percent": 7.5},
                {"product_id": second["id"], "quantity": 1},
            ],
            total,
        ),
        headers=seller,
    )
    assert reply.status_code == 201, reply.text
    sale = reply.json()
    assert (sale["total"], sale["units"], sale["invoice_status"]) == (float(total), 3, "paid")
    assert date.fromisoformat(sale["due_date"]) == date.fromisoformat(options["today"]) + timedelta(
        days=30
    )

    added = {t: n - before[t] for t, n in _counts().items()}
    assert added == {
        "sales_orders": 1,
        "sales_order_items": 2,
        "invoices": 1,
        "payments": 1,
        "journal_entries": 3,
        "journal_items": 6,
        "inventory_transactions": 2,
    }
    after = {p["id"]: p["in_stock"] for p in _products(client, seller, branch)}
    assert after[first["id"]] == first["in_stock"] - 2
    assert after[second["id"]] == second["in_stock"] - 1
    # Every entry balances, and the customer owes nothing.
    unbalanced = "SELECT count(*) FROM (SELECT 1 FROM journal_items GROUP BY journal_entry_id"
    assert _one(f"{unbalanced} HAVING sum(debit) <> sum(credit)) x") == 0
    assert (
        _one(
            "SELECT sum(i.debit - i.credit) FROM journal_items i"
            " JOIN journal_entries e ON e.id = i.journal_entry_id"
            " JOIN chart_of_accounts a ON a.id = i.account_id"
            " WHERE a.code = '1100' AND (e.description LIKE :a OR e.description LIKE :b)",
            a=f"%invoice {sale['invoice_id']} for%",
            b=f"%for invoice {sale['invoice_id']}",
        )
        == 0
    )

    # The agents' own tools see it, and so does the list.
    revenue = sales_service.get_branch_revenue(
        date.fromisoformat(options["today"]),
        date.fromisoformat(options["today"]),
        branch_id=branch,
        scope=BranchScope.all(),
    )
    assert float(revenue["revenue"]) == float(total)
    listed = client.get(SALES, headers=seller).json()
    assert listed["sales"][0] == sale
    assert sale["recorded_by"] == SELLER
    assert _one(
        "SELECT count(*) FROM app_audit_log WHERE action = 'sale_recorded' AND resource = :r",
        r=f"order:{sale['order_id']}",
    )


def test_paying_later_leaves_the_invoice_open(client, seller, options):  # noqa: F811
    product = _products(client, seller, options["branches"][0]["id"])[0]
    before = _counts()
    sale = client.post(
        SALES,
        json=_sale(
            options,
            [{"product_id": product["id"], "quantity": 1}],
            product["price"],
            payment_method=None,
        ),
        headers=seller,
    ).json()
    assert sale["invoice_status"] == "pending"
    added = {t: n - before[t] for t, n in _counts().items()}
    assert (added["payments"], added["journal_entries"]) == (0, 2)


def test_the_same_sale_sent_twice_is_recorded_once(client, seller, options):  # noqa: F811
    product = _products(client, seller, options["branches"][0]["id"])[0]
    body = _sale(options, [{"product_id": product["id"], "quantity": 1}], product["price"])
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda _: client.post(SALES, json=body, headers=seller), range(2)))
    assert [r.status_code for r in replies] == [201, 201]
    assert replies[0].json()["order_id"] == replies[1].json()["order_id"]
    assert client.get(SALES, headers=seller).json()["total"] == 1


def test_two_sales_cant_sell_the_last_one_twice(client, seller, options):  # noqa: F811
    branch = options["branches"][0]["id"]
    product = _products(client, seller, branch)[0]
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE inventory_stocks SET quantity = 1 WHERE product_id = :p"
                " AND warehouse_id IN (SELECT id FROM warehouses WHERE branch_id = :b)"
            ),
            {"p": product["id"], "b": branch},
        )
    bodies = [
        _sale(options, [{"product_id": product["id"], "quantity": 1}], product["price"])
        for _ in range(2)
    ]
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda b: client.post(SALES, json=b, headers=seller), bodies))
    assert sorted(r.status_code for r in replies) == [201, 409]
    refused = next(r for r in replies if r.status_code == 409)
    assert "Not enough stock" in refused.json()["error"]["message"]


def test_a_refused_sale_changes_nothing(client, seller, options):  # noqa: F811
    branch = options["branches"][0]["id"]
    first, second = _products(client, seller, branch)[:2]
    before = _counts()
    item = {"product_id": first["id"], "quantity": 1}
    price = first["price"]
    today = date.fromisoformat(options["today"])
    earliest = date.fromisoformat(options["earliest_date"])

    def status(items, total=price, **changes):
        body = _sale(options, items, total, **changes)
        return client.post(SALES, json=body, headers=seller).status_code

    # Not the price the server has.
    assert status([item], 1) == 409
    # The second product runs out after the first one's stock was taken.
    assert (
        status(
            [item, {"product_id": second["id"], "quantity": 9999}],
            Decimal(str(price)) + Decimal(str(second["price"])) * 9999,
        )
        == 409
    )
    assert status([item, item], price * 2) == 400
    assert status([{**item, "discount_percent": 10.01}]) == 400
    assert status([{**item, "quantity": 0}]) == 422
    assert status([]) == 422
    assert status([{**item, "product_id": 999_999}]) == 400
    assert status([item], customer_id=999_999) == 400
    assert status([item], customer_id=None) == 422
    assert status([item], payment_method="barter") == 422
    assert status([item], sale_date=str(today + timedelta(days=1))) == 400
    assert status([item], sale_date=str(earliest - timedelta(days=1))) == 400
    assert status([item], branch_id=999) == 400
    assert _counts() == before
    unchanged = _products(client, seller, branch)[0]
    assert unchanged["in_stock"] == first["in_stock"]


def test_a_new_customer_is_added_with_the_sale(client, seller, options):  # noqa: F811
    product = _products(client, seller, options["branches"][0]["id"])[0]
    new = {
        "name": "Pytest Buyer",
        "phone": "+91 98765 43210",
        "email": f"buyer@{MAIL}",
        "address": "1, Test Road, Kochi",
    }

    def record(customer):
        return client.post(
            SALES,
            json=_sale(
                options,
                [{"product_id": product["id"], "quantity": 1}],
                product["price"],
                customer_id=None,
                new_customer=customer,
            ),
            headers=seller,
        )

    assert record({**new, "phone": "call me"}).status_code == 400
    assert record({**new, "address": "x" * 37}).status_code == 400
    assert record(new).json()["customer"] == "Pytest Buyer"
    assert record({**new, "email": new["email"].upper()}).status_code == 409
    found = client.get(f"{SALES}/customers", params={"q": "pytest buy"}, headers=seller).json()
    assert [c["email"] for c in found] == [new["email"]]
    # A % is a character to look for, not a wildcard.
    assert client.get(f"{SALES}/customers", params={"q": "%%"}, headers=seller).json() == []


def test_only_sellers_and_only_their_branches(client, seller, options):  # noqa: F811
    with engine.connect() as conn:
        other = conn.execute(
            text("SELECT id FROM branches WHERE id <> ALL(:mine) LIMIT 1"),
            {"mine": [b["id"] for b in options["branches"]]},
        ).scalar_one()
    product = _products(client, seller, options["branches"][0]["id"])[0]
    body = _sale(options, [{"product_id": product["id"], "quantity": 1}], product["price"])
    assert client.post(SALES, json={**body, "branch_id": other}, headers=seller).status_code == 400
    params = {"branch_id": other}
    assert client.get(f"{SALES}/products", params=params, headers=seller).status_code == 400
    for username in (ADMIN, HR):
        headers = bearer(client, username)
        assert client.get(SALES, headers=headers).status_code == 403
        assert client.post(SALES, json=body, headers=headers).status_code == 403
