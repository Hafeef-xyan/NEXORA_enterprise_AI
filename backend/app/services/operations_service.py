
from datetime import date
from typing import Any

from sqlalchemy import text

from app.database.connection import engine


def _validate_date_range(
    start_date: date,
    end_date: date,
) -> None:
    if start_date > end_date:
        raise ValueError("start_date cannot be after end_date")


def get_procurement_summary(
    start_date: date,
    end_date: date,
    branch_id: int | None = None,
    status: str | None = None,
) -> dict[str, Any]:

    _validate_date_range(start_date, end_date)

    filters = [
        "po.order_date >= :start_date",
        "po.order_date <= :end_date",
    ]

    params: dict[str, Any] = {
        "start_date": start_date,
        "end_date": end_date,
    }

    if branch_id is not None:
        filters.append("po.branch_id = :branch_id")
        params["branch_id"] = branch_id

    if status is not None:
        filters.append("po.status = :status")
        params["status"] = status

    where_clause = " AND ".join(filters)

    query = text(f"""
        SELECT
            COUNT(po.id) AS purchase_order_count,
            COALESCE(SUM(po.total_amount), 0) AS total_procurement_value,
            COALESCE(AVG(po.total_amount), 0) AS average_order_value
        FROM purchase_orders AS po
        WHERE {where_clause}
    """)

    with engine.connect() as connection:
        result = connection.execute(
            query, params
        ).mappings().one()

    return {
        "purchase_order_count": int(result["purchase_order_count"]),
        "total_procurement_value": float(
            result["total_procurement_value"]
        ),
        "average_order_value": float(result["average_order_value"]),
        "branch_id": branch_id,
        "status": status,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    }


def get_purchase_order_details(
    purchase_order_id: int,
) -> dict[str, Any]:

    order_query = text("""
        SELECT
            po.id AS purchase_order_id,
            po.order_date,
            po.status,
            po.total_amount,
            v.id AS vendor_id,
            v.name AS vendor_name,
            v.contact_name,
            v.email AS vendor_email,
            b.id AS branch_id,
            b.name AS branch_name
        FROM purchase_orders AS po
        JOIN vendors AS v
            ON v.id = po.vendor_id
        JOIN branches AS b
            ON b.id = po.branch_id
        WHERE po.id = :purchase_order_id
    """)

    items_query = text("""
        SELECT
            poi.id AS item_id,
            p.id AS product_id,
            p.name AS product_name,
            p.sku,
            poi.quantity,
            poi.unit_cost,
            poi.quantity * poi.unit_cost AS line_total
        FROM purchase_order_items AS poi
        JOIN products AS p
            ON p.id = poi.product_id
        WHERE poi.purchase_order_id = :purchase_order_id
        ORDER BY poi.id
    """)

    with engine.connect() as connection:
        order = connection.execute(
            order_query,
            {"purchase_order_id": purchase_order_id},
        ).mappings().one_or_none()

        if order is None:
            raise ValueError(
                f"Purchase order {purchase_order_id} not found"
            )

        item_rows = connection.execute(
            items_query,
            {"purchase_order_id": purchase_order_id},
        ).mappings().all()

    items = [
        {
            "item_id": row["item_id"],
            "product_id": row["product_id"],
            "product_name": row["product_name"],
            "sku": row["sku"],
            "quantity": float(row["quantity"]),
            "unit_cost": float(row["unit_cost"]),
            "line_total": float(row["line_total"]),
        }
        for row in item_rows
    ]

    return {
        "purchase_order_id": order["purchase_order_id"],
        "order_date": order["order_date"].isoformat(),
        "status": order["status"],
        "total_amount": float(order["total_amount"]),
        "vendor": {
            "vendor_id": order["vendor_id"],
            "name": order["vendor_name"],
            "contact_name": order["contact_name"],
            "email": order["vendor_email"],
        },
        "branch": {
            "branch_id": order["branch_id"],
            "name": order["branch_name"],
        },
        "items": items,
    }


def get_vendor_procurement_summary(
    start_date: date,
    end_date: date,
    branch_id: int | None = None,
) -> list[dict[str, Any]]:

    _validate_date_range(start_date, end_date)

    filters = [
        "po.order_date >= :start_date",
        "po.order_date <= :end_date",
    ]

    params: dict[str, Any] = {
        "start_date": start_date,
        "end_date": end_date,
    }

    if branch_id is not None:
        filters.append("po.branch_id = :branch_id")
        params["branch_id"] = branch_id

    where_clause = " AND ".join(filters)

    query = text(f"""
        SELECT
            v.id AS vendor_id,
            v.name AS vendor_name,
            COUNT(po.id) AS purchase_order_count,
            COALESCE(SUM(po.total_amount), 0) AS total_procurement_value,
            COALESCE(AVG(po.total_amount), 0) AS average_order_value,
            COUNT(DISTINCT po.branch_id) AS branch_count
        FROM vendors AS v
        JOIN purchase_orders AS po
            ON po.vendor_id = v.id
        WHERE {where_clause}
        GROUP BY v.id, v.name
        ORDER BY total_procurement_value DESC
    """)

    with engine.connect() as connection:
        rows = connection.execute(
            query, params
        ).mappings().all()

    return [
        {
            "vendor_id": row["vendor_id"],
            "vendor_name": row["vendor_name"],
            "purchase_order_count": int(row["purchase_order_count"]),
            "total_procurement_value": float(
                row["total_procurement_value"]
            ),
            "average_order_value": float(row["average_order_value"]),
            "branch_count": int(row["branch_count"]),
        }
        for row in rows
    ]


def get_production_summary(
    start_date: date,
    end_date: date,
    warehouse_id: int | None = None,
    status: str | None = None,
) -> dict[str, Any]:

    _validate_date_range(start_date, end_date)

    filters = [
        "po.start_date >= :start_date",
        "po.start_date <= :end_date",
    ]

    params: dict[str, Any] = {
        "start_date": start_date,
        "end_date": end_date,
    }

    if warehouse_id is not None:
        filters.append("po.warehouse_id = :warehouse_id")
        params["warehouse_id"] = warehouse_id

    if status is not None:
        filters.append("po.status = :status")
        params["status"] = status

    where_clause = " AND ".join(filters)

    query = text(f"""
        SELECT
            COUNT(po.id) AS production_order_count,
            COALESCE(SUM(po.quantity), 0) AS total_planned_quantity,
            COALESCE(AVG(po.quantity), 0) AS average_order_quantity
        FROM production_orders AS po
        WHERE {where_clause}
    """)

    status_query = text(f"""
        SELECT
            po.status,
            COUNT(po.id) AS order_count,
            COALESCE(SUM(po.quantity), 0) AS planned_quantity
        FROM production_orders AS po
        WHERE {where_clause}
        GROUP BY po.status
        ORDER BY po.status
    """)

    with engine.connect() as connection:
        summary = connection.execute(
            query, params
        ).mappings().one()

        status_rows = connection.execute(
            status_query, params
        ).mappings().all()

    return {
        "production_order_count": int(
            summary["production_order_count"]
        ),
        "total_planned_quantity": float(
            summary["total_planned_quantity"]
        ),
        "average_order_quantity": float(
            summary["average_order_quantity"]
        ),
        "status_breakdown": [
            {
                "status": row["status"],
                "order_count": int(row["order_count"]),
                "planned_quantity": float(row["planned_quantity"]),
            }
            for row in status_rows
        ],
        "warehouse_id": warehouse_id,
        "status_filter": status,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
    }


def get_production_order_details(
    production_order_id: int,
) -> dict[str, Any]:

    order_query = text("""
        SELECT
            po.id AS production_order_id,
            po.start_date,
            po.end_date,
            po.status,
            po.quantity,
            p.id AS product_id,
            p.name AS product_name,
            p.sku,
            w.id AS warehouse_id,
            w.name AS warehouse_name,
            w.location AS warehouse_location,
            b.id AS branch_id,
            b.name AS branch_name
        FROM production_orders AS po
        JOIN products AS p
            ON p.id = po.product_id
        JOIN warehouses AS w
            ON w.id = po.warehouse_id
        JOIN branches AS b
            ON b.id = w.branch_id
        WHERE po.id = :production_order_id
    """)

    routing_query = text("""
        SELECT
            pr.id AS routing_id,
            pr.sequence,
            pr.setup_time,
            pr.run_time,
            wc.id AS work_center_id,
            wc.name AS work_center_name,
            wc.hourly_cost
        FROM production_routing AS pr
        JOIN work_centers AS wc
            ON wc.id = pr.work_center_id
        WHERE pr.production_order_id = :production_order_id
        ORDER BY pr.sequence
    """)

    with engine.connect() as connection:
        order = connection.execute(
            order_query,
            {"production_order_id": production_order_id},
        ).mappings().one_or_none()

        if order is None:
            raise ValueError(
                f"Production order {production_order_id} not found"
            )

        routing_rows = connection.execute(
            routing_query,
            {"production_order_id": production_order_id},
        ).mappings().all()

    routing = [
        {
            "routing_id": row["routing_id"],
            "sequence": row["sequence"],
            "setup_time": float(row["setup_time"]),
            "run_time": float(row["run_time"]),
            "work_center": {
                "id": row["work_center_id"],
                "name": row["work_center_name"],
                "hourly_cost": float(row["hourly_cost"]),
            },
        }
        for row in routing_rows
    ]

    return {
        "production_order_id": order["production_order_id"],
        "start_date": order["start_date"].isoformat(),
        "end_date": order["end_date"].isoformat(),
        "status": order["status"],
        "quantity": float(order["quantity"]),
        "product": {
            "product_id": order["product_id"],
            "name": order["product_name"],
            "sku": order["sku"],
        },
        "warehouse": {
            "warehouse_id": order["warehouse_id"],
            "name": order["warehouse_name"],
            "location": order["warehouse_location"],
        },
        "branch": {
            "branch_id": order["branch_id"],
            "name": order["branch_name"],
        },
        "routing": routing,
    }
