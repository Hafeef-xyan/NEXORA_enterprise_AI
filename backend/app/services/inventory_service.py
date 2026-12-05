from datetime import date, datetime, time, timedelta
from typing import Any

from sqlalchemy import text

from app.database.connection import engine


def _validate_date_range(
    start_date: date,
    end_date: date,
) -> None:
    if start_date > end_date:
        raise ValueError("start_date cannot be after end_date")


def get_inventory_summary(
    branch_id: int | None = None,
) -> dict[str, Any]:

    branch_filter = ""
    params: dict[str, Any] = {}

    if branch_id is not None:
        branch_filter = "WHERE w.branch_id = :branch_id"
        params["branch_id"] = branch_id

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

    with engine.connect() as connection:
        result = connection.execute(
            query, params
        ).mappings().one()

    return {
        "product_count": int(result["product_count"]),
        "warehouse_count": int(result["warehouse_count"]),
        "total_stock_quantity": float(
            result["total_stock_quantity"]
        ),
        "estimated_inventory_cost": float(
            result["estimated_inventory_cost"]
        ),
        "branch_id": branch_id,
    }


def get_product_stock(
    product_id: int | None = None,
    product_name: str | None = None,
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

    stock_query = text("""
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
        ORDER BY w.name
    """)

    if product_id is not None:
        product_query = text(
            product_select + """
                WHERE p.id = :product_id
            """
        )
        product_params = {"product_id": product_id}

    else:
        product_query = text(
            product_select + """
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
        product_params = {"product_name": product_name.strip()}

    with engine.connect() as connection:
        product = connection.execute(
            product_query,
            product_params,
        ).mappings().one_or_none()

        if product is None:
            raise ValueError(
                f"No matching product found for: "
                f"{product_name or product_id}"
            )

        stock_rows = connection.execute(
            stock_query,
            {"product_id": product["product_id"]},
        ).mappings().all()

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

    total_quantity = sum(
        item["quantity"] for item in warehouses
    )

    return {
        "product_id": product["product_id"],
        "product_name": product["product_name"],
        "sku": product["sku"],
        "barcode": product["barcode"],
        "category_name": product["category_name"],
        "unit_cost": float(product["cost"]),
        "selling_price": float(product["price"]),
        "total_stock_quantity": total_quantity,
        "warehouse_count": len(warehouses),
        "warehouses": warehouses,
    }

def get_warehouse_stock(
    warehouse_id: int | None = None,
    warehouse_name: str | None = None,
    limit: int = 100,
) -> dict[str, Any]:

    if warehouse_id is None and not warehouse_name:
        raise ValueError("Provide warehouse_id or warehouse_name.")

        warehouse_by_id_query = text("""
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
    """)

    warehouse_by_name_query = text("""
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
            w.name ILIKE :search
            OR w.location ILIKE :search
            OR b.name ILIKE :search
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
            warehouse_rows = connection.execute(
                warehouse_by_id_query,
                {"warehouse_id": warehouse_id},
            ).mappings().all()
        else:
            search = f"%{warehouse_name.strip()}%"
            warehouse_rows = connection.execute(
                warehouse_by_name_query,
                {"search": search},
            ).mappings().all()

        if not warehouse_rows:
            return {
                "status": "not_found",
                "message": f"No warehouse matched: {warehouse_id or warehouse_name}",
            }

        if len(warehouse_rows) > 1:
            return {
                "status": "ambiguous",
                "message": "Multiple warehouses matched. Please specify one.",
                "matches": [dict(row) for row in warehouse_rows],
            }

        warehouse = warehouse_rows[0]

        stock_rows = connection.execute(
            stock_query,
            {
                "warehouse_id": warehouse["warehouse_id"],
                "limit": limit,
            },
        ).mappings().all()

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
    product_id: int | None = None,
    warehouse_id: int | None = None,
    transaction_type: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:

    _validate_date_range(start_date, end_date)

    filters = [
        "it.transaction_date >= :start_datetime",
        "it.transaction_date < :end_datetime",
    ]

    params: dict[str, Any] = {
        "start_datetime": datetime.combine(
            start_date, time.min
        ),
        "end_datetime": datetime.combine(
            end_date + timedelta(days=1), time.min
        ),
        "limit": limit,
    }

    if product_id is not None:
        filters.append("it.product_id = :product_id")
        params["product_id"] = product_id

    if warehouse_id is not None:
        filters.append("it.warehouse_id = :warehouse_id")
        params["warehouse_id"] = warehouse_id

    if transaction_type is not None:
        filters.append(
            "it.transaction_type = :transaction_type"
        )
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

    with engine.connect() as connection:
        rows = connection.execute(
            query, params
        ).mappings().all()

    return [
        {
            "transaction_id": row["transaction_id"],
            "transaction_date": row[
                "transaction_date"
            ].isoformat(),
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
) -> list[dict[str, Any]]:

    _validate_date_range(start_date, end_date)

    filters = [
        "it.transaction_date >= :start_datetime",
        "it.transaction_date < :end_datetime",
    ]

    params: dict[str, Any] = {
        "start_datetime": datetime.combine(
            start_date, time.min
        ),
        "end_datetime": datetime.combine(
            end_date + timedelta(days=1), time.min
        ),
    }

    if product_id is not None:
        filters.append("it.product_id = :product_id")
        params["product_id"] = product_id

    if warehouse_id is not None:
        filters.append("it.warehouse_id = :warehouse_id")
        params["warehouse_id"] = warehouse_id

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
        rows = connection.execute(
            query, params
        ).mappings().all()

    return [
        {
            "transaction_type": row["transaction_type"],
            "transaction_count": int(row["transaction_count"]),
            "total_quantity": float(row["total_quantity"]),
        }
        for row in rows
    ]
