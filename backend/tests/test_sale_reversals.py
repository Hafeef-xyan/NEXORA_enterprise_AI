"""Cancelling (sales:record) and refunding (sales:refund) a recorded sale:
who may do it, and that every figure ends up right. Real database."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import text

from app.auth import service
from app.auth.branch_access import BranchScope
from app.database.connection import engine
from app.services import (
    alerts_service,
    finance_service,
    insights_service,
    inventory_service,
    sales_service,
)
from app.services.sale_reversal_service import SoldItem, refund_amount
from tests.test_accounts import PASSWORD, bearer, client  # noqa: F401 (client is a fixture)
from tests.test_employees import ADMIN, ELSEWHERE, HR, SELLER, staff  # noqa: F401
from tests.test_sales_entry import (  # noqa: F401 (seller and options are fixtures)
    SALES,
    _one,
    _products,
    _sale,
    options,
    seller,
)

pytestmark = pytest.mark.db
ALL = BranchScope.all()


@pytest.fixture
def finance(client, seller, staff):  # noqa: F811
    """The headers of someone in Finance (the HR person, moved there)."""

    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET role = 'fin' WHERE username = :u"), {"u": HR})
    yield bearer(client, HR)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM app_sale_refunds"))


def _figures(day):
    """What the reports say about the sale's day, and the whole ledger."""

    start = end = day
    with engine.connect() as conn:
        ledger = conn.execute(
            text(
                "SELECT a.code, sum(i.debit - i.credit) FROM journal_items i"
                " JOIN chart_of_accounts a ON a.id = i.account_id GROUP BY a.code"
            )
        ).all()
        stock = conn.execute(text("SELECT id, quantity FROM inventory_stocks ORDER BY id")).all()
    return {
        "summary": sales_service.get_sales_summary(start, end, scope=ALL),
        "branches": sales_service.compare_branch_sales(start, end, scope=ALL),
        "top": sales_service.get_top_selling_products(start, end, scope=ALL)["products"],
        "invoices": finance_service.get_invoice_summary(start, end, scope=ALL),
        "payments": finance_service.get_payment_summary(start, end, scope=ALL),
        "ledger": sorted(map(tuple, ledger)),
        "stock": sorted(map(tuple, stock)),
        "span": insights_service.data_span(),
    }


def _record(client, seller, options, quantity=3, discount="7.5", **changes):  # noqa: F811
    product = _products(client, seller, options["branches"][0]["id"])[0]
    full = Decimal(str(product["price"])) * quantity
    off = (full * Decimal(discount) / 100).quantize(Decimal("0.01"), "ROUND_HALF_UP")
    item = {"product_id": product["id"], "quantity": quantity, "discount_percent": discount}
    reply = client.post(SALES, json=_sale(options, [item], full - off, **changes), headers=seller)
    assert reply.status_code == 201, reply.text
    return reply.json(), product


def _refund(client, headers, sale, items, amount, **changes):  # noqa: F811
    return client.post(
        f"{SALES}/{sale['order_id']}/refunds",
        json={
            "request_id": str(uuid4()),
            "items": [{"product_id": p, "quantity": q} for p, q in items],
            "restock": True,
            "reason": "Customer changed their mind",
            "expected_amount": str(amount),
            **changes,
        },
        headers=headers,
    )


def _cancel(client, headers, sale, reason="Entered twice"):  # noqa: F811
    return client.post(
        f"{SALES}/{sale['order_id']}/cancel", json={"reason": reason}, headers=headers
    )


@pytest.mark.parametrize("payment", ["UPI", None])
def test_a_cancelled_sale_leaves_no_trace_in_the_figures(client, seller, options, payment):  # noqa: F811
    today = date.fromisoformat(options["today"])
    before = _figures(today)
    sale, _ = _record(client, seller, options, payment_method=payment)
    assert _figures(today) != before

    detail = client.get(f"{SALES}/{sale['order_id']}", headers=seller).json()
    assert (detail["can_cancel"], detail["can_refund"]) == (True, False)
    reply = _cancel(client, seller, sale)
    assert reply.status_code == 200, reply.text
    assert reply.json()["sale"]["cancelled"] is True
    assert reply.json()["cancelled_by"] == SELLER
    assert reply.json()["can_cancel"] is False
    assert _figures(today) == before
    # Nobody is chased for it once it would be overdue.
    late = today + timedelta(days=31)
    assert sale["invoice_id"] not in {r["id"] for r in alerts_service._invoices_overdue(late, ALL)}
    # Again changes nothing.
    assert _cancel(client, seller, sale).status_code == 200
    assert _figures(today) == before
    assert _one(
        "SELECT count(*) FROM app_audit_log WHERE action = 'sale_cancelled' AND resource = :r",
        r=f"order:{sale['order_id']}",
    )


def test_a_sale_is_cancelled_only_on_its_day(client, seller, options):  # noqa: F811
    sale, _ = _record(client, seller, options)
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE app_recorded_sales SET recorded_at = :t WHERE sales_order_id = :i"),
            {"t": datetime.now(UTC) - timedelta(days=1), "i": sale["order_id"]},
        )
    reply = _cancel(client, seller, sale)
    assert reply.status_code == 409
    assert "Finance can refund it" in reply.json()["error"]["message"]


def test_a_refund_in_parts_returns_exactly_what_was_paid(client, seller, options, finance):  # noqa: F811
    today = date.fromisoformat(options["today"])
    before = _figures(today)
    sale, product = _record(client, seller, options)
    line = SoldItem(
        product["id"], "", Decimal(str(product["price"])), 3, Decimal(str(sale["total"])), 0
    )
    first = refund_amount(line, 1)

    reply = _refund(client, finance, sale, [(product["id"], 1)], first)
    assert reply.status_code == 200, reply.text
    detail = reply.json()
    assert detail["sale"]["refunded"] == float(first)
    assert (detail["items"][0]["returned"], detail["can_refund"]) == (1, True)
    assert detail["refunds"][0]["refunded_by"] == HR
    summary = sales_service.get_sales_summary(today, today, scope=ALL)
    # Less revenue, still one order.
    assert summary["total_revenue"] == pytest.approx(sale["total"] - float(first))
    assert summary["order_count"] == before["summary"]["order_count"] + 1
    order = sales_service.get_order_details(sale["order_id"], scope=ALL)
    assert order["refunded_amount"] == float(first)

    rest = Decimal(str(sale["total"])) - first
    detail = _refund(client, finance, sale, [(product["id"], 2)], rest).json()
    assert detail["sale"]["refunded"] == sale["total"]
    assert detail["can_refund"] is False
    after = _figures(today)
    # Money, stock and the ledger are back; one order was made, for nothing.
    assert (after["ledger"], after["stock"]) == (before["ledger"], before["stock"])
    assert after["summary"]["total_revenue"] == pytest.approx(before["summary"]["total_revenue"])
    for key in ("incoming_payments", "net_payment_movement"):
        assert after["payments"][key] == pytest.approx(before["payments"][key])
    for key in ("total_invoiced", "total_received", "outstanding_amount"):
        assert after["invoices"][key] == pytest.approx(before["invoices"][key])
    assert after["invoices"]["invoice_count"] == before["invoices"]["invoice_count"] + 1
    # Nothing is left to refund.
    assert _refund(client, finance, sale, [(product["id"], 1)], first).status_code == 409


def test_a_refund_of_an_unpaid_sale_lowers_what_is_owed(client, seller, options, finance):  # noqa: F811
    today = date.fromisoformat(options["today"])
    before = _figures(today)
    sale, product = _record(client, seller, options, discount="0", payment_method=None)
    price = Decimal(str(product["price"]))
    late = today + timedelta(days=31)

    assert _refund(client, finance, sale, [(product["id"], 1)], price).status_code == 200
    # No money moved: they owe two of the three.
    assert finance_service.get_payment_summary(today, today, scope=ALL) == before["payments"]
    owed = {r["id"]: r["amount"] for r in alerts_service._invoices_overdue(late, ALL)}
    assert owed[sale["invoice_id"]] == pytest.approx(float(price * 2))

    assert _refund(client, finance, sale, [(product["id"], 2)], price * 2).status_code == 200
    owed = {r["id"] for r in alerts_service._invoices_overdue(late, ALL)}
    assert sale["invoice_id"] not in owed
    assert _figures(today)["ledger"] == before["ledger"]


def test_a_part_paid_sale_gives_back_only_the_money_paid(client, seller, options, finance):  # noqa: F811
    today = date.fromisoformat(options["today"])
    sale, product = _record(client, seller, options, quantity=2, discount="0", payment_method=None)
    price = Decimal(str(product["price"]))
    # The ERP takes a payment of one and a half.
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO payments (account_id, amount, invoice_id, payment_date,"
                " payment_method) VALUES (1, :a, :i, :d, 'card')"
            ),
            {"a": price * Decimal("1.5"), "i": sale["invoice_id"], "d": today},
        )
    detail = _refund(client, finance, sale, [(product["id"], 2)], price * 2).json()
    assert detail["payment_method"] == "card"
    back = _one(
        "SELECT sum(amount) FROM payments WHERE amount < 0 AND payment_method = 'card'"
        " AND invoice_id > :i",
        i=sale["invoice_id"],
    )
    assert back == -(price * Decimal("1.5"))


def test_damaged_goods_stay_off_the_shelf(client, seller, options, finance):  # noqa: F811
    today = date.fromisoformat(options["today"])
    sale, product = _record(client, seller, options, quantity=1, discount="0")
    stock = _figures(today)["stock"]
    amount = product["price"]
    reply = _refund(client, finance, sale, [(product["id"], 1)], amount, restock=False)
    assert reply.json()["refunds"][0]["restocked"] is False
    assert _figures(today)["stock"] == stock


def test_the_same_refund_sent_twice_is_made_once(client, seller, options, finance):  # noqa: F811
    sale, product = _record(client, seller, options, quantity=2, discount="0")
    same = {"request_id": str(uuid4())}

    def send(_):
        return _refund(client, finance, sale, [(product["id"], 1)], product["price"], **same)

    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(send, range(2)))
    assert [r.status_code for r in replies] == [200, 200]
    assert len(replies[1].json()["refunds"]) == len(replies[0].json()["refunds"]) == 1


def test_cancelling_and_refunding_at_once_does_one_of_them(client, seller, options, finance):  # noqa: F811
    sale, product = _record(client, seller, options, quantity=1, discount="0")
    with ThreadPoolExecutor(2) as pool:
        cancelled = pool.submit(_cancel, client, seller, sale)
        refunded = pool.submit(
            _refund, client, finance, sale, [(product["id"], 1)], product["price"]
        )
    assert sorted([cancelled.result().status_code, refunded.result().status_code]) == [200, 409]


def test_a_refund_is_checked(client, seller, options, finance):  # noqa: F811
    sale, product = _record(client, seller, options, discount="0")
    today = date.fromisoformat(options["today"])
    before, price, one = _figures(today), product["price"], [(product["id"], 1)]
    assert _refund(client, finance, sale, one, 1).status_code == 409
    assert _refund(client, finance, sale, [(product["id"], 4)], price * 4).status_code == 409
    assert _refund(client, finance, sale, one * 2, price * 2).status_code == 400
    assert _refund(client, finance, sale, [(999_999, 1)], price).status_code == 400
    assert _refund(client, finance, sale, [], 0).status_code == 422
    assert _refund(client, finance, sale, one, price, reason="   x   ").status_code == 400
    assert _refund(client, finance, {"order_id": 1}, one, price).status_code == 404
    assert _figures(today) == before


def test_who_may_undo_a_sale(client, seller, options, finance, staff):  # noqa: F811
    sale, product = _record(client, seller, options, discount="0")
    one, price = [(product["id"], 1)], product["price"]
    # Finance refunds but doesn't cancel or sell; the seller the reverse.
    assert _refund(client, seller, sale, one, price).status_code == 403
    assert _cancel(client, finance, sale).status_code == 403
    assert client.get(f"{SALES}/options", headers=finance).status_code == 403
    assert client.get(SALES, headers=finance).json()["sales"][0]["order_id"] == sale["order_id"]
    admin = bearer(client, ADMIN)
    assert client.get(f"{SALES}/{sale['order_id']}", headers=admin).status_code == 403
    assert _refund(client, admin, sale, one, price).status_code == 403

    # Another branch's people are told it doesn't exist.
    service.set_password(ELSEWHERE, PASSWORD)
    other = bearer(client, ELSEWHERE)
    assert client.get(f"{SALES}/{sale['order_id']}", headers=other).status_code == 404
    assert _cancel(client, other, sale).status_code == 404

    # A seller who moved to Finance can't refund their own sale.
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET role = 'fin' WHERE username = :u"), {"u": SELLER})
    mine = bearer(client, SELLER)
    assert client.get(f"{SALES}/{sale['order_id']}", headers=mine).json()["can_refund"] is False
    reply = _refund(client, mine, sale, one, price)
    assert reply.status_code == 409
    assert "someone else" in reply.json()["error"]["message"]


def test_stock_movements_and_pace_see_the_return(client, seller, options):  # noqa: F811
    today = date.fromisoformat(options["today"])
    sale, _ = _record(client, seller, options)
    _cancel(client, seller, sale)
    moves = {
        m["transaction_type"]: m["total_quantity"]
        for m in inventory_service.get_inventory_movement_summary(today, today, scope=ALL)
    }
    assert moves == {"sale_dispatch": 3.0, "sale_return": 3.0}
    # As if it never sold: no product runs out sooner because of it.
    rows = alerts_service._low_stock(today, ALL, 10_000)
    assert all(row["days_left"] is None for row in rows)
