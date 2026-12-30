from datetime import date
from typing import Any

from sqlalchemy import text

from app.auth.branch_access import (
    BranchScope,
    coverage,
    ensure_branch_allowed,
    require_all_branches,
)
from app.database.connection import engine

# Every function takes the caller's branch scope (keyword-only, no
# default) and limits its SQL to it: see app/auth/branch_access.py.
# Invoices follow their sales order's branch and bills their purchase
# order's. The general ledger (journals, accounts) has no branch, so it
# is only for callers who may see every branch.


def _validate_date_range(start_date: date, end_date: date) -> None:
    if start_date > end_date:
        raise ValueError("start_date cannot be after end_date")


def get_account_activity(
    start_date: date,
    end_date: date,
    account_id: int | None = None,
    *,
    scope: BranchScope,
) -> list[dict[str, Any]]:

    require_all_branches(scope, "the general ledger")
    _validate_date_range(start_date, end_date)

    query = text("""
        WITH account_activity AS (
            SELECT
                ji.account_id,
                SUM(ji.debit) AS total_debit,
                SUM(ji.credit) AS total_credit
            FROM journal_items AS ji
            JOIN journal_entries AS je
                ON je.id = ji.journal_entry_id
            WHERE je.entry_date >= :start_date
              AND je.entry_date <= :end_date
            GROUP BY ji.account_id
        )
        SELECT
            coa.id AS account_id,
            coa.code AS account_code,
            coa.name AS account_name,
            coa.type AS account_type,
            COALESCE(aa.total_debit, 0) AS total_debit,
            COALESCE(aa.total_credit, 0) AS total_credit,
            COALESCE(aa.total_debit, 0)
                - COALESCE(aa.total_credit, 0) AS net_debit_movement
        FROM chart_of_accounts AS coa
        LEFT JOIN account_activity AS aa
            ON aa.account_id = coa.id
        WHERE (
            CAST(:account_id AS INTEGER) IS NULL
            OR coa.id = CAST(:account_id AS INTEGER)
        )
        ORDER BY coa.code
    """)

    with engine.connect() as connection:
        results = (
            connection.execute(
                query,
                {
                    "start_date": start_date,
                    "end_date": end_date,
                    "account_id": account_id,
                },
            )
            .mappings()
            .all()
        )

    return [
        {
            "account_id": row["account_id"],
            "account_code": row["account_code"],
            "account_name": row["account_name"],
            "account_type": row["account_type"],
            "total_debit": float(row["total_debit"]),
            "total_credit": float(row["total_credit"]),
            "net_debit_movement": float(row["net_debit_movement"]),
        }
        for row in results
    ]


def get_invoice_summary(
    start_date: date,
    end_date: date,
    branch_id: int | None = None,
    status: str | None = None,
    *,
    scope: BranchScope,
) -> dict[str, Any]:

    _validate_date_range(start_date, end_date)

    filters = [
        "i.invoice_date >= :start_date",
        "i.invoice_date <= :end_date",
    ]

    params: dict[str, Any] = {
        "start_date": start_date,
        "end_date": end_date,
    }

    if branch_id is not None:
        filters.append("so.branch_id = :branch_id")
        params["branch_id"] = branch_id

    scope_sql, scope_params = scope.sql_filter("so.branch_id")
    filters.append(scope_sql)
    params.update(scope_params)

    if status is not None:
        filters.append("i.status = :status")
        params["status"] = status
    else:
        # Nobody owes a cancelled invoice.
        filters.append("i.status <> 'cancelled'")

    where_clause = " AND ".join(filters)

    query = text(f"""
        WITH invoice_payments AS (
            SELECT
                invoice_id,
                SUM(amount) AS paid_amount
            FROM payments
            GROUP BY invoice_id
        )
        SELECT
            -- A credit note (negative) lowers the amounts; it is no invoice.
            COUNT(i.id) FILTER (WHERE i.total_amount >= 0) AS invoice_count,
            COALESCE(SUM(i.total_amount), 0) AS total_invoiced,
            COALESCE(SUM(ip.paid_amount), 0) AS total_received,
            COALESCE(
                SUM(i.total_amount - COALESCE(ip.paid_amount, 0)),
                0
            ) AS outstanding_amount
        FROM invoices AS i
        JOIN sales_orders AS so
            ON so.id = i.sales_order_id
        LEFT JOIN invoice_payments AS ip
            ON ip.invoice_id = i.id
        WHERE {where_clause}
    """)

    with engine.connect() as connection:
        if branch_id is not None:
            ensure_branch_allowed(connection, scope, branch_id)
        result = connection.execute(query, params).mappings().one()
        covered = coverage(connection, scope) if branch_id is None else None

    return {
        "invoice_count": int(result["invoice_count"]),
        "total_invoiced": float(result["total_invoiced"]),
        "total_received": float(result["total_received"]),
        "outstanding_amount": float(result["outstanding_amount"]),
        "branch_id": branch_id,
        "branches_covered": covered,
        "status": status,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    }


def get_bill_summary(
    start_date: date,
    end_date: date,
    branch_id: int | None = None,
    status: str | None = None,
    *,
    scope: BranchScope,
) -> dict[str, Any]:

    _validate_date_range(start_date, end_date)

    filters = [
        "b.bill_date >= :start_date",
        "b.bill_date <= :end_date",
    ]

    params: dict[str, Any] = {
        "start_date": start_date,
        "end_date": end_date,
    }

    if branch_id is not None:
        filters.append("po.branch_id = :branch_id")
        params["branch_id"] = branch_id

    scope_sql, scope_params = scope.sql_filter("po.branch_id")
    filters.append(scope_sql)
    params.update(scope_params)

    if status is not None:
        filters.append("b.status = :status")
        params["status"] = status

    where_clause = " AND ".join(filters)

    query = text(f"""
        WITH bill_payments AS (
            SELECT
                bill_id,
                SUM(amount) AS paid_amount
            FROM bill_payments
            GROUP BY bill_id
        )
        SELECT
            COUNT(b.id) AS bill_count,
            COALESCE(SUM(b.total_amount), 0) AS total_billed,
            COALESCE(SUM(bp.paid_amount), 0) AS total_paid,
            COALESCE(
                SUM(b.total_amount - COALESCE(bp.paid_amount, 0)),
                0
            ) AS outstanding_amount
        FROM bills AS b
        JOIN purchase_orders AS po
            ON po.id = b.purchase_order_id
        LEFT JOIN bill_payments AS bp
            ON bp.bill_id = b.id
        WHERE {where_clause}
    """)

    with engine.connect() as connection:
        if branch_id is not None:
            ensure_branch_allowed(connection, scope, branch_id)
        result = connection.execute(query, params).mappings().one()
        covered = coverage(connection, scope) if branch_id is None else None

    return {
        "bill_count": int(result["bill_count"]),
        "total_billed": float(result["total_billed"]),
        "total_paid": float(result["total_paid"]),
        "outstanding_amount": float(result["outstanding_amount"]),
        "branch_id": branch_id,
        "branches_covered": covered,
        "status": status,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    }


def get_payment_summary(
    start_date: date,
    end_date: date,
    branch_id: int | None = None,
    *,
    scope: BranchScope,
) -> dict[str, Any]:

    _validate_date_range(start_date, end_date)

    incoming_branch_filter = ""
    outgoing_branch_filter = ""

    params: dict[str, Any] = {
        "start_date": start_date,
        "end_date": end_date,
    }

    if branch_id is not None:
        incoming_branch_filter = "AND so.branch_id = :branch_id"
        outgoing_branch_filter = "AND po.branch_id = :branch_id"
        params["branch_id"] = branch_id

    incoming_scope, scope_params = scope.sql_filter("so.branch_id")
    outgoing_scope, _ = scope.sql_filter("po.branch_id")
    incoming_branch_filter += f" AND {incoming_scope}"
    outgoing_branch_filter += f" AND {outgoing_scope}"
    params.update(scope_params)

    query = text(f"""
        SELECT
            (
                SELECT COALESCE(SUM(p.amount), 0)
                FROM payments AS p
                JOIN invoices AS i
                    ON i.id = p.invoice_id
                JOIN sales_orders AS so
                    ON so.id = i.sales_order_id
                WHERE p.payment_date >= :start_date
                  AND p.payment_date <= :end_date
                  {incoming_branch_filter}
            ) AS incoming_payments,

            (
                SELECT COALESCE(SUM(bp.amount), 0)
                FROM bill_payments AS bp
                JOIN bills AS b
                    ON b.id = bp.bill_id
                JOIN purchase_orders AS po
                    ON po.id = b.purchase_order_id
                WHERE bp.payment_date >= :start_date
                  AND bp.payment_date <= :end_date
                  {outgoing_branch_filter}
            ) AS outgoing_payments
    """)

    with engine.connect() as connection:
        if branch_id is not None:
            ensure_branch_allowed(connection, scope, branch_id)
        result = connection.execute(query, params).mappings().one()
        covered = coverage(connection, scope) if branch_id is None else None

    incoming = float(result["incoming_payments"])
    outgoing = float(result["outgoing_payments"])

    return {
        "incoming_payments": incoming,
        "outgoing_payments": outgoing,
        "net_payment_movement": incoming - outgoing,
        "branch_id": branch_id,
        "branches_covered": covered,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    }


def get_journal_entry_details(
    entry_id: int,
    *,
    scope: BranchScope,
) -> dict[str, Any]:

    require_all_branches(scope, "the general ledger")

    query = text("""
        SELECT
            je.id AS entry_id,
            je.description,
            je.entry_date,
            je.reference,
            j.id AS journal_id,
            j.code AS journal_code,
            j.name AS journal_name,
            ji.id AS item_id,
            coa.id AS account_id,
            coa.code AS account_code,
            coa.name AS account_name,
            coa.type AS account_type,
            ji.debit,
            ji.credit
        FROM journal_entries AS je
        JOIN journals AS j
            ON j.id = je.journal_id
        LEFT JOIN journal_items AS ji
            ON ji.journal_entry_id = je.id
        LEFT JOIN chart_of_accounts AS coa
            ON coa.id = ji.account_id
        WHERE je.id = :entry_id
        ORDER BY ji.id
    """)

    with engine.connect() as connection:
        rows = connection.execute(query, {"entry_id": entry_id}).mappings().all()

    if not rows:
        raise ValueError(f"Journal entry with id {entry_id} not found")

    first = rows[0]

    items = [
        {
            "item_id": row["item_id"],
            "account_id": row["account_id"],
            "account_code": row["account_code"],
            "account_name": row["account_name"],
            "account_type": row["account_type"],
            "debit": float(row["debit"]),
            "credit": float(row["credit"]),
        }
        for row in rows
        if row["item_id"] is not None
    ]

    total_debit = sum(item["debit"] for item in items)
    total_credit = sum(item["credit"] for item in items)

    return {
        "entry_id": first["entry_id"],
        "description": first["description"],
        "entry_date": first["entry_date"].isoformat(),
        "reference": first["reference"],
        "journal": {
            "id": first["journal_id"],
            "code": first["journal_code"],
            "name": first["journal_name"],
        },
        "items": items,
        "total_debit": total_debit,
        "total_credit": total_credit,
        "is_balanced": abs(total_debit - total_credit) < 0.01,
    }
