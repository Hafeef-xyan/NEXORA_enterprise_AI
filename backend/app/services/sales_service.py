from datetime import date
from typing import Any

from sqlalchemy import bindparam, text

from app.auth.branch_access import (
    BranchScope,
    coverage,
    ensure_branch_allowed,
    not_found_message,
)
from app.database.connection import engine

# Every function takes the caller's branch scope (keyword-only, no
# default) and limits its SQL to it: see app/auth/branch_access.py.


# Initial NEXORA sales-reporting rule:
# completed and shipped orders count as sales.
SALES_STATUSES = ("completed", "shipped")
# A refund is an order of its own with this status and negative amounts,
# dated when the money went back. It lowers revenue and units, and isn't
# counted as an order.
RETURNED = "returned"
REVENUE_STATUSES = (*SALES_STATUSES, RETURNED)
REVENUE_BASIS = "completed and shipped orders, less refunds"


def get_branch_revenue(
    start_date: date,
    end_date: date,
    branch_id: int | None = None,
    branch_name: str | None = None,
    *,
    scope: BranchScope,
) -> dict[str, Any]:
    """
    Return revenue for one branch over an inclusive date range.

    Provide exactly one of branch_id or branch_name.
    branch_name supports a full name or a unique partial name.
    """

    if start_date > end_date:
        raise ValueError("start_date cannot be after end_date")

    if branch_name is not None:
        if branch_id is not None:
            raise ValueError("Provide exactly one of branch_id or branch_name")
        branch_id = _resolve_branch_id(branch_name)
    elif branch_id is None:
        raise ValueError("Provide exactly one of branch_id or branch_name")

    query = text("""
        SELECT
            b.id AS branch_id,
            b.name AS branch_name,
            COALESCE(SUM(so.total_amount), 0) AS revenue,
            COUNT(so.id) FILTER (WHERE so.status <> 'returned') AS order_count
        FROM branches AS b
        LEFT JOIN sales_orders AS so
            ON so.branch_id = b.id
            AND so.order_date >= :start_date
            AND so.order_date <= :end_date
            AND so.status IN :statuses
        WHERE b.id = :branch_id
        GROUP BY b.id, b.name
    """).bindparams(bindparam("statuses", expanding=True))

    with engine.connect() as connection:
        ensure_branch_allowed(connection, scope, branch_id, branch_name)
        result = (
            connection.execute(
                query,
                {
                    "branch_id": branch_id,
                    "start_date": start_date,
                    "end_date": end_date,
                    "statuses": REVENUE_STATUSES,
                },
            )
            .mappings()
            .one_or_none()
        )

    if result is None:
        raise ValueError(f"Branch with id {branch_id} not found")

    return {
        "branch_id": result["branch_id"],
        "branch_name": result["branch_name"],
        "revenue": float(result["revenue"]),
        "order_count": int(result["order_count"]),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "included_statuses": list(SALES_STATUSES),
        "revenue_basis": REVENUE_BASIS,
    }


def get_sales_summary(
    start_date: date | None = None,
    end_date: date | None = None,
    branch_id: int | None = None,
    branch_name: str | None = None,
    *,
    scope: BranchScope,
) -> dict[str, Any]:
    """
    Return sales metrics for an optional date range and branch.

    Without a branch: every branch in the caller's scope.

    Provide either branch_id or branch_name to filter by branch.
    branch_name supports a full name or a unique partial name.
    If neither is provided, return metrics for all branches.
    """

    if (start_date is None) != (end_date is None):
        raise ValueError("Provide both start_date and end_date, or neither")

    if start_date and end_date and start_date > end_date:
        raise ValueError("start_date cannot be after end_date")

    if branch_id is not None and branch_name is not None:
        raise ValueError("Provide either branch_id or branch_name, not both")

    if branch_name is not None:
        branch_id = _resolve_branch_id(branch_name)

    filters = ["so.status IN :statuses"]

    params: dict[str, Any] = {
        "statuses": REVENUE_STATUSES,
    }

    if start_date is not None:
        filters.append("so.order_date >= :start_date")
        filters.append("so.order_date <= :end_date")
        params["start_date"] = start_date
        params["end_date"] = end_date

    if branch_id is not None:
        filters.append("so.branch_id = :branch_id")
        params["branch_id"] = branch_id

    scope_sql, scope_params = scope.sql_filter("so.branch_id")
    filters.append(scope_sql)
    params.update(scope_params)

    where_clause = " AND ".join(filters)

    query = text(f"""
        SELECT
            COUNT(*) FILTER (WHERE so.status <> 'returned') AS order_count,
            COALESCE(SUM(so.total_amount), 0) AS total_revenue,
            COALESCE(
                SUM(so.total_amount)
                    / NULLIF(COUNT(*) FILTER (WHERE so.status <> 'returned'), 0),
                0
            ) AS average_order_value,
            COUNT(*) FILTER (
                WHERE so.status = 'completed'
            ) AS completed_orders,
            COUNT(*) FILTER (
                WHERE so.status = 'shipped'
            ) AS shipped_orders
        FROM sales_orders AS so
        WHERE {where_clause}
    """).bindparams(bindparam("statuses", expanding=True))

    with engine.connect() as connection:
        if branch_id is not None:
            ensure_branch_allowed(connection, scope, branch_id, branch_name)
        result = (
            connection.execute(
                query,
                params,
            )
            .mappings()
            .one()
        )
        covered = coverage(connection, scope) if branch_id is None else None

    return {
        "order_count": int(result["order_count"]),
        "total_revenue": float(result["total_revenue"]),
        "average_order_value": float(result["average_order_value"]),
        "completed_orders": int(result["completed_orders"]),
        "shipped_orders": int(result["shipped_orders"]),
        "branch_id": branch_id,
        "branch_name": branch_name,
        "branches_covered": covered,
        "start_date": (start_date.isoformat() if start_date else None),
        "end_date": (end_date.isoformat() if end_date else None),
        "included_statuses": list(SALES_STATUSES),
        "revenue_basis": REVENUE_BASIS,
    }


def get_order_details(
    order_id: int,
    *,
    scope: BranchScope,
) -> dict[str, Any]:
    """
    Retrieve an order with its branch, customer and product details.

    An order in a branch outside the caller's scope is reported as not
    found.
    """

    order_query = text("""
        SELECT
            so.id AS order_id,
            so.order_date,
            so.status,
            so.total_amount,
            b.id AS branch_id,
            b.name AS branch_name,
            c.id AS customer_id,
            c.name AS customer_name,
            c.email AS customer_email,
            (
                SELECT -COALESCE(SUM(back.total_amount), 0)
                FROM app_sale_refunds AS r
                JOIN sales_orders AS back ON back.id = r.return_order_id
                WHERE r.sales_order_id = so.id
            ) AS refunded_amount
        FROM sales_orders AS so
        JOIN branches AS b
            ON b.id = so.branch_id
        LEFT JOIN customers AS c
            ON c.id = so.customer_id
        WHERE so.id = :order_id
    """)

    items_query = text("""
        SELECT
            soi.product_id,
            p.name AS product_name,
            p.sku,
            soi.quantity,
            soi.unit_price,
            soi.discount
        FROM sales_order_items AS soi
        JOIN products AS p
            ON p.id = soi.product_id
        WHERE soi.sales_order_id = :order_id
        ORDER BY soi.product_id
    """)

    with engine.connect() as connection:
        order = (
            connection.execute(
                order_query,
                {"order_id": order_id},
            )
            .mappings()
            .one_or_none()
        )

        if order is None or not scope.allows(order["branch_id"]):
            raise ValueError(not_found_message("Order", order_id, scope))

        items = (
            connection.execute(
                items_query,
                {"order_id": order_id},
            )
            .mappings()
            .all()
        )

    return {
        "order_id": order["order_id"],
        "order_date": order["order_date"].isoformat(),
        "status": order["status"],
        "total_amount": float(order["total_amount"]),
        "refunded_amount": float(order["refunded_amount"]),
        "branch": {
            "branch_id": order["branch_id"],
            "branch_name": order["branch_name"],
        },
        "customer": {
            "customer_id": order["customer_id"],
            "customer_name": order["customer_name"],
            "customer_email": order["customer_email"],
        },
        "items": [
            {
                "product_id": item["product_id"],
                "product_name": item["product_name"],
                "sku": item["sku"],
                "quantity": float(item["quantity"]),
                "unit_price": float(item["unit_price"]),
                "discount": float(item["discount"]),
            }
            for item in items
        ],
        "item_count": len(items),
    }


def get_top_selling_products(
    start_date: date | None = None,
    end_date: date | None = None,
    branch_id: int | None = None,
    branch_name: str | None = None,
    limit: int = 10,
    *,
    scope: BranchScope,
) -> dict[str, Any]:
    """
    Return products ranked by total units sold.

    Optionally filter by date range and branch.
    Provide either branch_id or branch_name, not both.
    branch_name supports a full name or a unique partial name.
    Gross sales are calculated before line-item discounts.
    """

    if (start_date is None) != (end_date is None):
        raise ValueError("Provide both start_date and end_date, or neither")

    if start_date and end_date and start_date > end_date:
        raise ValueError("start_date cannot be after end_date")

    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")

    if branch_id is not None and branch_name is not None:
        raise ValueError("Provide either branch_id or branch_name, not both")

    if branch_name is not None:
        branch_id = _resolve_branch_id(branch_name)

    sql = """
        SELECT
            p.id AS product_id,
            p.name AS product_name,
            p.sku,
            pc.name AS category_name,
            COALESCE(SUM(soi.quantity), 0) AS units_sold,
            COALESCE(SUM(soi.quantity * soi.unit_price), 0)
                AS gross_sales_before_discount,
            COUNT(DISTINCT so.id) FILTER (WHERE so.status <> 'returned')
                AS order_count
        FROM sales_order_items AS soi
        JOIN sales_orders AS so ON so.id = soi.sales_order_id
        JOIN products AS p ON p.id = soi.product_id
        LEFT JOIN product_categories AS pc ON pc.id = p.category_id
        WHERE so.status IN :statuses
    """

    params: dict[str, Any] = {"statuses": REVENUE_STATUSES}
    filters = []

    if start_date is not None:
        filters.append("so.order_date >= :start_date")
        params["start_date"] = start_date

    if end_date is not None:
        filters.append("so.order_date <= :end_date")
        params["end_date"] = end_date

    if branch_id is not None:
        filters.append("so.branch_id = :branch_id")
        params["branch_id"] = branch_id

    scope_sql, scope_params = scope.sql_filter("so.branch_id")
    filters.append(scope_sql)
    params.update(scope_params)

    if filters:
        sql += " AND " + " AND ".join(filters)

    sql += """
        GROUP BY p.id, p.name, p.sku, pc.name
        ORDER BY units_sold DESC, p.id
        LIMIT :limit
    """
    params["limit"] = limit

    query = text(sql).bindparams(bindparam("statuses", expanding=True))

    with engine.connect() as connection:
        if branch_id is not None:
            ensure_branch_allowed(connection, scope, branch_id, branch_name)
        results = connection.execute(query, params).mappings().all()
        covered = coverage(connection, scope) if branch_id is None else None

    return {
        "filters": {
            "start_date": (start_date.isoformat() if start_date else None),
            "end_date": (end_date.isoformat() if end_date else None),
            "branch_id": branch_id,
            "branch_name": branch_name,
        },
        "branches_covered": covered,
        "included_statuses": list(SALES_STATUSES),
        "revenue_basis": REVENUE_BASIS,
        "products": [
            {
                "product_id": row["product_id"],
                "product_name": row["product_name"],
                "sku": row["sku"],
                "category_name": row["category_name"],
                "units_sold": float(row["units_sold"]),
                "gross_sales_before_discount": float(row["gross_sales_before_discount"]),
                "order_count": int(row["order_count"]),
            }
            for row in results
        ],
        "result_count": len(results),
    }


def compare_branch_sales(
    start_date: date,
    end_date: date,
    branch_names: list[str] | None = None,
    *,
    scope: BranchScope,
) -> dict[str, Any]:
    """
    Compare branch revenue and order counts over an inclusive date range.

    If branch_names is provided, compare those branches; each must be
    in the caller's scope. Each name may be a full name or a unique
    partial name. If omitted, compare every branch in the scope.
    """

    if start_date > end_date:
        raise ValueError("start_date cannot be after end_date")

    branch_ids = None

    if branch_names is not None:
        if len(branch_names) < 2:
            raise ValueError("Provide at least two branch names to compare")

        branch_ids = [_resolve_branch_id(name) for name in branch_names]

        if len(set(branch_ids)) != len(branch_ids):
            raise ValueError("The branch names resolve to duplicate branches")

    query_text = """
        SELECT
            b.id AS branch_id,
            b.name AS branch_name,
            COALESCE(SUM(so.total_amount), 0) AS revenue,
            COUNT(so.id) FILTER (WHERE so.status <> 'returned') AS order_count
        FROM branches AS b
        LEFT JOIN sales_orders AS so
            ON so.branch_id = b.id
            AND so.order_date >= :start_date
            AND so.order_date <= :end_date
            AND so.status IN :statuses
    """

    scope_sql, scope_params = scope.sql_filter("b.id")
    query_text += f"\nWHERE {scope_sql}"

    if branch_ids is not None:
        query_text += " AND b.id IN :branch_ids"

    query_text += """
        GROUP BY b.id, b.name
        ORDER BY revenue DESC, b.id
    """

    query = text(query_text).bindparams(bindparam("statuses", expanding=True))

    if branch_ids is not None:
        query = query.bindparams(bindparam("branch_ids", expanding=True))

    params = {
        "start_date": start_date,
        "end_date": end_date,
        "statuses": REVENUE_STATUSES,
    }

    params.update(scope_params)

    if branch_ids is not None:
        params["branch_ids"] = branch_ids

    with engine.connect() as connection:
        for branch_id, name in zip(branch_ids or [], branch_names or [], strict=True):
            ensure_branch_allowed(connection, scope, branch_id, name)
        results = (
            connection.execute(
                query,
                params,
            )
            .mappings()
            .all()
        )
        covered = coverage(connection, scope)

    branches = [
        {
            "branch_id": row["branch_id"],
            "branch_name": row["branch_name"],
            "revenue": float(row["revenue"]),
            "order_count": int(row["order_count"]),
        }
        for row in results
    ]

    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "included_statuses": list(SALES_STATUSES),
        "revenue_basis": REVENUE_BASIS,
        "branches_covered": covered,
        "branches": branches,
        "branch_count": len(branches),
    }


def _resolve_branch_id(branch_name: str) -> int:
    """Resolve a branch name or unique partial name to its ID."""

    name = branch_name.strip().casefold()

    if not name:
        raise ValueError("branch_name cannot be empty")

    with engine.connect() as connection:
        rows = connection.execute(text("SELECT id, name FROM branches")).mappings().all()

    # Prefer an exact case-insensitive match.
    exact_matches = [row for row in rows if row["name"].strip().casefold() == name]

    if len(exact_matches) == 1:
        return int(exact_matches[0]["id"])

    # Otherwise allow a unique partial match, e.g. "Kochi".
    partial_matches = [row for row in rows if name in row["name"].strip().casefold()]

    if len(partial_matches) == 1:
        return int(partial_matches[0]["id"])

    if not partial_matches:
        available = ", ".join(row["name"] for row in rows)
        raise ValueError(f"No branch matched '{branch_name}'. Available branches: {available}")

    matches = ", ".join(row["name"] for row in partial_matches)
    raise ValueError(
        f"'{branch_name}' matches multiple branches: {matches}. "
        "Please provide a more specific branch name."
    )
