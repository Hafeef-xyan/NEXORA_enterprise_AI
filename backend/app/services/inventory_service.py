from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import text

from app.auth.branch_access import (
    BranchScope,
    coverage,
    ensure_branch_allowed,
    ensure_warehouse_allowed,
)
from app.database.connection import engine

# Every function takes the caller's branch scope (keyword-only, no
# default) and limits its SQL to it: see app/auth/branch_access.py.
# Stock and transactions follow their warehouse's branch; products are
# shared master data.


def _no_warehouse(what: Any, scope: BranchScope) -> str:
    where = "" if scope.all_branches else " in the branches you can access"
    return f"No warehouse matched: {what}{where}"


def _validate_date_range(
    start_date: date,
    end_date: date,
) -> None:
    if start_date > end_date:
        raise ValueError("start_date cannot be after end_date")


def get_inventory_summary(
    branch_name: str | None = None,
    *,
    scope: BranchScope,
) -> dict[str, Any]:

    scope_sql, params = scope.sql_filter("w.branch_id")
    branch_filter = f"WHERE {scope_sql}"
    resolved_branch_id: int | None = None

    with engine.connect() as connection:
        if branch_name is not None:
            branch_query = text("""
                SELECT id, name
                FROM branches
                WHERE LOWER(name) = LOWER(:branch_name)
                LIMIT 1
            """)

            branch = (
                connection.execute(
                    branch_query,
                    {"branch_name": branch_name.strip()},
                )
                .mappings()
                .one_or_none()
            )

            if branch is None:
                raise ValueError(f"No branch found with name: {branch_name}")

            resolved_branch_id = branch["id"]
            ensure_branch_allowed(connection, scope, resolved_branch_id, branch["name"])
            branch_filter += " AND w.branch_id = :branch_id"
            params["branch_id"] = resolved_branch_id

        query = text(f"""
            SELECT
                COUNT(DISTINCT s.product_id) AS product_count,
                COUNT(DISTINCT s.warehouse_id) AS warehouse_count,
                COALESCE(SUM(s.quantity), 0) AS total_stock_quantity,
                COALESCE(
                    SUM(s.quantity * p.cost), 0
                ) AS estimated_inventory_cost
            FROM inventory_stocks AS s
            JOIN products AS p
                ON p.id = s.product_id
            JOIN warehouses AS w
                ON w.id = s.warehouse_id
            {branch_filter}
        """)

        result = connection.execute(query, params).mappings().one()
        covered = coverage(connection, scope) if branch_name is None else None

    return {
        "product_count": int(result["product_count"]),
        "warehouse_count": int(result["warehouse_count"]),
        "total_stock_quantity": float(result["total_stock_quantity"]),
        "estimated_inventory_cost": float(result["estimated_inventory_cost"]),
        "branch_name": branch_name,
        "branches_covered": covered,
    }


def get_product_stock(
    product_id: int | None = None,
    product_name: str | None = None,
    *,
    scope: BranchScope,
) -> dict[str, Any]:
    if product_id is None and not product_name:
        raise ValueError("Provide either product_id or product_name")

    if product_id is not None and product_name:
        raise ValueError("Provide product_id or product_name, not both")

    if product_name and len(product_name.strip()) < 3:
        raise ValueError("Provide at least 3 characters of the product name")

    product_select = """
        SELECT
            p.id AS product_id,
            p.name AS product_name,
            p.sku,
            p.barcode,
            p.cost,
            p.price,
            pc.name AS category_name
        FROM products AS p
        JOIN product_categories AS pc
            ON pc.id = p.category_id
    """

    scope_sql, scope_params = scope.sql_filter("w.branch_id")
    stock_query = text(f"""
        SELECT
            w.id AS warehouse_id,
            w.name AS warehouse_name,
            w.location,
            b.id AS branch_id,
            b.name AS branch_name,
            s.quantity
        FROM inventory_stocks AS s
        JOIN warehouses AS w
            ON w.id = s.warehouse_id
        JOIN branches AS b
            ON b.id = w.branch_id
        WHERE s.product_id = :product_id
          AND {scope_sql}
        ORDER BY w.name
    """)

    if product_id is not None:
        product_query = text(
            product_select
            + """
                WHERE p.id = :product_id
            """
        )
        product_params: dict[str, Any] = {"product_id": product_id}

    else:
        product_query = text(
            product_select
            + """
                WHERE
                    p.name ILIKE '%' || CAST(:product_name AS TEXT) || '%'
                    OR similarity(
                        LOWER(p.name),
                        LOWER(CAST(:product_name AS TEXT))
                    ) >= 0.25
                ORDER BY
                    CASE
                        WHEN LOWER(p.name) =
                             LOWER(CAST(:product_name AS TEXT))
                        THEN 1
                        WHEN p.name ILIKE
                             '%' || CAST(:product_name AS TEXT) || '%'
                        THEN 2
                        ELSE 3
                    END,
                    similarity(
                        LOWER(p.name),
                        LOWER(CAST(:product_name AS TEXT))
                    ) DESC
                LIMIT 1
            """
        )
        product_params = {"product_name": (product_name or "").strip()}

    with engine.connect() as connection:
        product = (
            connection.execute(
                product_query,
                product_params,
            )
            .mappings()
            .one_or_none()
        )

        if product is None:
            raise ValueError(f"No matching product found for: {product_name or product_id}")

        stock_rows = (
            connection.execute(
                stock_query,
                {"product_id": product["product_id"], **scope_params},
            )
            .mappings()
            .all()
        )
        covered = coverage(connection, scope)

    warehouses = [
        {
            "warehouse_id": row["warehouse_id"],
            "warehouse_name": row["warehouse_name"],
            "location": row["location"],
            "branch_id": row["branch_id"],
            "branch_name": row["branch_name"],
            "quantity": float(row["quantity"]),
        }
        for row in stock_rows
    ]

    total_quantity = sum(item["quantity"] for item in warehouses)

    return {
        "product_id": product["product_id"],
        "product_name": product["product_name"],
        "sku": product["sku"],
        "barcode": product["barcode"],
        "category_name": product["category_name"],
        "unit_cost": float(product["cost"]),
        "selling_price": float(product["price"]),
        "total_stock_quantity": total_quantity,
        "branches_covered": covered,
        "warehouse_count": len(warehouses),
        "warehouses": warehouses,
    }


def get_warehouse_stock(
    warehouse_id: int | None = None,
    warehouse_name: str | None = None,
    limit: int = 100,
    *,
    scope: BranchScope,
) -> dict[str, Any]:

    if warehouse_id is None and not warehouse_name:
        raise ValueError("Provide warehouse_id or warehouse_name.")

    scope_sql, scope_params = scope.sql_filter("w.branch_id")

    warehouse_by_id_query = text(f"""
        SELECT
            w.id AS warehouse_id,
            w.name AS warehouse_name,
            w.location,
            b.id AS branch_id,
            b.name AS branch_name
        FROM warehouses AS w
        JOIN branches AS b
            ON b.id = w.branch_id
        WHERE w.id = :warehouse_id
          AND {scope_sql}
    """)

    warehouse_by_name_query = text(f"""
        SELECT
            w.id AS warehouse_id,
            w.name AS warehouse_name,
            w.location,
            b.id AS branch_id,
            b.name AS branch_name
        FROM warehouses AS w
        JOIN branches AS b
            ON b.id = w.branch_id
        WHERE
            (
                w.name ILIKE :search
                OR w.location ILIKE :search
                OR b.name ILIKE :search
            )
            AND {scope_sql}
    """)

    stock_query = text("""
        SELECT
            p.id AS product_id,
            p.name AS product_name,
            p.sku,
            pc.name AS category_name,
            s.quantity,
            p.cost
        FROM inventory_stocks AS s
        JOIN products AS p
            ON p.id = s.product_id
        JOIN product_categories AS pc
            ON pc.id = p.category_id
        WHERE s.warehouse_id = :warehouse_id
        ORDER BY s.quantity DESC, p.name
        LIMIT :limit
    """)

    with engine.connect() as connection:
        if warehouse_id is not None:
            warehouse_rows = (
                connection.execute(
                    warehouse_by_id_query,
                    {"warehouse_id": warehouse_id, **scope_params},
                )
                .mappings()
                .all()
            )
        else:
            search = f"%{(warehouse_name or '').strip()}%"
            warehouse_rows = (
                connection.execute(
                    warehouse_by_name_query,
                    {"search": search, **scope_params},
                )
                .mappings()
                .all()
            )

        if not warehouse_rows:
            return {
                "status": "not_found",
                "message": _no_warehouse(warehouse_id or warehouse_name, scope),
            }

        if len(warehouse_rows) > 1:
            return {
                "status": "ambiguous",
                "message": "Multiple warehouses matched. Please specify one.",
                "matches": [dict(row) for row in warehouse_rows],
            }

        warehouse = warehouse_rows[0]

        stock_rows = (
            connection.execute(
                stock_query,
                {
                    "warehouse_id": warehouse["warehouse_id"],
                    "limit": limit,
                },
            )
            .mappings()
            .all()
        )

    products = [
        {
            "product_id": row["product_id"],
            "product_name": row["product_name"],
            "sku": row["sku"],
            "category_name": row["category_name"],
            "quantity": float(row["quantity"]),
            "unit_cost": float(row["cost"]),
        }
        for row in stock_rows
    ]

    return {
        "status": "success",
        "warehouse_id": warehouse["warehouse_id"],
        "warehouse_name": warehouse["warehouse_name"],
        "location": warehouse["location"],
        "branch_id": warehouse["branch_id"],
        "branch_name": warehouse["branch_name"],
        "returned_product_count": len(products),
        "products": products,
        "limit": limit,
    }


def get_inventory_transaction_history(
    start_date: date,
    end_date: date,
    product_name: str,
    warehouse_name: str,
    transaction_type: str | None = None,
    limit: int = 100,
    *,
    scope: BranchScope,
) -> list[dict[str, Any]]:
    """
    Return inventory transaction history for a product in a warehouse.

    Identify the product by name and the warehouse by name or location.
    Product names may be partial or slightly misspelled.
    """

    _validate_date_range(start_date, end_date)

    if not product_name or len(product_name.strip()) < 3:
        raise ValueError("Provide at least 3 characters of the product name")

    if not warehouse_name or not warehouse_name.strip():
        raise ValueError("warehouse_name cannot be empty")

    if not 1 <= limit <= 500:
        raise ValueError("limit must be between 1 and 500")

    product_name = product_name.strip()
    warehouse_name = warehouse_name.strip()

    with engine.connect() as connection:
        product_query = text("""
            SELECT p.id, p.name
            FROM products AS p
            WHERE
                p.name ILIKE '%' || :product_name || '%'
                OR similarity(
                    LOWER(p.name),
                    LOWER(:product_name)
                ) >= 0.25
            ORDER BY
                CASE
                    WHEN LOWER(p.name) = LOWER(:product_name)
                    THEN 1
                    WHEN p.name ILIKE '%' || :product_name || '%'
                    THEN 2
                    ELSE 3
                END,
                similarity(
                    LOWER(p.name),
                    LOWER(:product_name)
                ) DESC
            LIMIT 1
        """)

        product = (
            connection.execute(
                product_query,
                {"product_name": product_name},
            )
            .mappings()
            .one_or_none()
        )

        if product is None:
            raise ValueError(f"No matching product found for: {product_name}")

        scope_sql, scope_params = scope.sql_filter("w.branch_id")
        warehouse_query = text(f"""
            SELECT w.id, w.name, w.location
            FROM warehouses AS w
            WHERE
                (
                    w.name ILIKE '%' || :warehouse_name || '%'
                    OR w.location ILIKE '%' || :warehouse_name || '%'
                )
                AND {scope_sql}
            ORDER BY
                CASE
                    WHEN LOWER(w.name) = LOWER(:warehouse_name)
                    THEN 1
                    WHEN LOWER(w.location) = LOWER(:warehouse_name)
                    THEN 2
                    ELSE 3
                END,
                w.name
            LIMIT 1
        """)

        warehouse = (
            connection.execute(
                warehouse_query,
                {"warehouse_name": warehouse_name, **scope_params},
            )
            .mappings()
            .one_or_none()
        )

        if warehouse is None:
            raise ValueError(_no_warehouse(warehouse_name, scope))

        filters = [
            "it.transaction_date >= :start_datetime",
            "it.transaction_date < :end_datetime",
            "it.product_id = :product_id",
            "it.warehouse_id = :warehouse_id",
        ]

        params: dict[str, Any] = {
            "start_datetime": datetime.combine(start_date, time.min),
            "end_datetime": datetime.combine(end_date + timedelta(days=1), time.min),
            "product_id": product["id"],
            "warehouse_id": warehouse["id"],
            "limit": limit,
        }

        if transaction_type is not None:
            filters.append("it.transaction_type = :transaction_type")
            params["transaction_type"] = transaction_type

        where_clause = " AND ".join(filters)

        query = text(f"""
            SELECT
                it.id AS transaction_id,
                it.transaction_date,
                it.transaction_type,
                it.quantity,
                p.id AS product_id,
                p.name AS product_name,
                p.sku,
                w.id AS warehouse_id,
                w.name AS warehouse_name,
                w.location
            FROM inventory_transactions AS it
            JOIN products AS p
                ON p.id = it.product_id
            JOIN warehouses AS w
                ON w.id = it.warehouse_id
            WHERE {where_clause}
            ORDER BY it.transaction_date DESC, it.id DESC
            LIMIT :limit
        """)

        rows = connection.execute(query, params).mappings().all()

    return [
        {
            "transaction_id": row["transaction_id"],
            "transaction_date": row["transaction_date"].isoformat(),
            "transaction_type": row["transaction_type"],
            "quantity": float(row["quantity"]),
            "product_id": row["product_id"],
            "product_name": row["product_name"],
            "sku": row["sku"],
            "warehouse_id": row["warehouse_id"],
            "warehouse_name": row["warehouse_name"],
            "location": row["location"],
        }
        for row in rows
    ]


def get_inventory_movement_summary(
    start_date: date,
    end_date: date,
    product_id: int | None = None,
    warehouse_id: int | None = None,
    *,
    scope: BranchScope,
) -> list[dict[str, Any]]:

    _validate_date_range(start_date, end_date)

    filters = [
        "it.transaction_date >= :start_datetime",
        "it.transaction_date < :end_datetime",
    ]

    params: dict[str, Any] = {
        "start_datetime": datetime.combine(start_date, time.min),
        "end_datetime": datetime.combine(end_date + timedelta(days=1), time.min),
    }

    if product_id is not None:
        filters.append("it.product_id = :product_id")
        params["product_id"] = product_id

    if warehouse_id is not None:
        filters.append("it.warehouse_id = :warehouse_id")
        params["warehouse_id"] = warehouse_id

    scope_sql, scope_params = scope.sql_filter("w.branch_id")
    filters.append(f"it.warehouse_id IN (SELECT w.id FROM warehouses AS w WHERE {scope_sql})")
    params.update(scope_params)

    where_clause = " AND ".join(filters)

    query = text(f"""
        SELECT
            it.transaction_type,
            COUNT(it.id) AS transaction_count,
            COALESCE(SUM(it.quantity), 0) AS total_quantity
        FROM inventory_transactions AS it
        WHERE {where_clause}
        GROUP BY it.transaction_type
        ORDER BY it.transaction_type
    """)

    with engine.connect() as connection:
        if warehouse_id is not None:
            ensure_warehouse_allowed(connection, scope, warehouse_id)
        rows = connection.execute(query, params).mappings().all()

    return [
        {
            "transaction_type": row["transaction_type"],
            "transaction_count": int(row["transaction_count"]),
            "total_quantity": float(row["total_quantity"]),
        }
        for row in rows
    ]
