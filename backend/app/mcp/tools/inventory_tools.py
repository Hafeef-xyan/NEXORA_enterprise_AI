
from datetime import date
from typing import Any

from mcp.server.mcpserver import MCPServer
from app.services import inventory_service


def _parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            "Date must use YYYY-MM-DD format"
        ) from exc


def _validate_date_range(
    start_date: date,
    end_date: date,
) -> None:
    if start_date > end_date:
        raise ValueError(
            "start_date cannot be after end_date"
        )


def register_inventory_tools(mcp: MCPServer) -> None:

    @mcp.tool()
    def get_inventory_summary(
        branch_id: int | None = None,
    ) -> dict[str, Any]:
        """
        Get an overall inventory summary including the number
        of stocked products, warehouses, total stock quantity
        and estimated inventory cost.

        Optionally filter by branch.
        """

        if branch_id is not None and branch_id <= 0:
            raise ValueError("branch_id must be positive")

        return inventory_service.get_inventory_summary(
            branch_id=branch_id
        )

    @mcp.tool()
    def get_product_stock(
        product_id: int,
    ) -> dict[str, Any]:
        """
        Get stock availability for a product across warehouses,
        including its product details and total quantity.
        """

        if product_id <= 0:
            raise ValueError("product_id must be positive")

        return inventory_service.get_product_stock(
            product_id=product_id
        )

    @mcp.tool()
    def get_warehouse_stock(
        warehouse_id: int,
        limit: int = 100,
    ) -> dict[str, Any]:
        """
        List products and their available quantities
        in a particular warehouse.

        Limit controls the maximum number of products returned.
        """

        if warehouse_id <= 0:
            raise ValueError("warehouse_id must be positive")

        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")

        return inventory_service.get_warehouse_stock(
            warehouse_id=warehouse_id,
            limit=limit,
        )

    @mcp.tool()
    def get_inventory_transaction_history(
        start_date: str,
        end_date: str,
        product_id: int | None = None,
        warehouse_id: int | None = None,
        transaction_type: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """
        Retrieve inventory transactions within a date range.

        Optionally filter by product, warehouse and transaction type.
        Results are ordered from newest to oldest.
        """

        parsed_start = _parse_date(start_date)
        parsed_end = _parse_date(end_date)

        _validate_date_range(parsed_start, parsed_end)

        if product_id is not None and product_id <= 0:
            raise ValueError("product_id must be positive")

        if warehouse_id is not None and warehouse_id <= 0:
            raise ValueError("warehouse_id must be positive")

        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")

        return inventory_service.get_inventory_transaction_history(
            start_date=parsed_start,
            end_date=parsed_end,
            product_id=product_id,
            warehouse_id=warehouse_id,
            transaction_type=transaction_type,
            limit=limit,
        )

    @mcp.tool()
    def get_inventory_movement_summary(
        start_date: str,
        end_date: str,
        product_id: int | None = None,
        warehouse_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        Summarize inventory transactions by transaction type,
        including transaction count and recorded quantity.

        Optionally filter by product and warehouse.
        """

        parsed_start = _parse_date(start_date)
        parsed_end = _parse_date(end_date)

        _validate_date_range(parsed_start, parsed_end)

        if product_id is not None and product_id <= 0:
            raise ValueError("product_id must be positive")

        if warehouse_id is not None and warehouse_id <= 0:
            raise ValueError("warehouse_id must be positive")

        return inventory_service.get_inventory_movement_summary(
            start_date=parsed_start,
            end_date=parsed_end,
            product_id=product_id,
            warehouse_id=warehouse_id,
        )
