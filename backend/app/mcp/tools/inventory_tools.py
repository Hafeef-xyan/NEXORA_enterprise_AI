from datetime import date
from typing import Any

from mcp.server.mcpserver import MCPServer

from app.mcp.tools.common import (
    handle_tool_validation,
    parse_date,
    validate_date_range,
)
from app.mcp.scope import current_scope
from app.services import inventory_service


def register_inventory_tools(mcp: MCPServer) -> None:

    @mcp.tool()
    @handle_tool_validation
    def get_inventory_summary(
        branch_name: str | None = None,
    ) -> dict[str, Any]:
        """
        Get an overall inventory summary including the number
        of stocked products, warehouses, total stock quantity
        and estimated inventory cost.

        Optionally filter by branch name.
        """
        if branch_name is not None and not branch_name.strip():
            raise ValueError("branch_name cannot be empty")

        return inventory_service.get_inventory_summary(
            scope=current_scope(),
            branch_name=branch_name.strip() if branch_name else None
        )

    @mcp.tool()
    @handle_tool_validation
    def get_product_stock(
        product_name: str,
    ) -> dict[str, Any]:
        """
        Get stock availability for a product across warehouses.

        Identify the product by its name.
        Product names may be partial or slightly misspelled.
        """

        if not product_name or not product_name.strip():
            raise ValueError("product_name cannot be empty")

        if len(product_name.strip()) < 3:
            raise ValueError(
                "Provide at least 3 characters of the product name"
            )

        return inventory_service.get_product_stock(
            scope=current_scope(),
            product_name=product_name.strip(),
        )

    @mcp.tool()
    @handle_tool_validation
    def get_warehouse_stock(
        warehouse_name: str,
        limit: int = 100,
    ) -> dict[str, Any]:
        """
        List products and their available quantities
        in a particular warehouse.

        Identify the warehouse by its name or location.
        Limit controls the maximum number of products returned.
        """

        if not warehouse_name or not warehouse_name.strip():
            raise ValueError("warehouse_name must not be empty")

        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")

        return inventory_service.get_warehouse_stock(
            scope=current_scope(),
            warehouse_name=warehouse_name.strip(),
            limit=limit,
        )

    @mcp.tool()
    @handle_tool_validation
    def get_inventory_transaction_history(
        start_date: date,
        end_date: date,
        product_name: str,
        warehouse_name: str,
        transaction_type: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """
        Get inventory transaction history for a product in a warehouse
        within an inclusive date range.

        Identify the product by name and the warehouse by name or location.
        Product names may be partial or slightly misspelled.
        """

        validate_date_range(start_date, end_date)

        if not product_name or len(product_name.strip()) < 3:
            raise ValueError(
                "Provide at least 3 characters of the product name"
            )

        if not warehouse_name or not warehouse_name.strip():
            raise ValueError("warehouse_name cannot be empty")

        if transaction_type is not None and not transaction_type.strip():
            raise ValueError("transaction_type cannot be empty")

        if not 1 <= limit <= 500:
            raise ValueError("limit must be between 1 and 500")

        return inventory_service.get_inventory_transaction_history(
            scope=current_scope(),
            start_date=start_date,
            end_date=end_date,
            product_name=product_name.strip(),
            warehouse_name=warehouse_name.strip(),
            transaction_type=transaction_type.strip()
            if transaction_type
            else None,
            limit=limit,
        )

    @mcp.tool()
    @handle_tool_validation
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

        parsed_start = parse_date(start_date)
        parsed_end = parse_date(end_date)

        validate_date_range(parsed_start, parsed_end)

        if product_id is not None and product_id <= 0:
            raise ValueError("product_id must be positive")

        if warehouse_id is not None and warehouse_id <= 0:
            raise ValueError("warehouse_id must be positive")

        return inventory_service.get_inventory_movement_summary(
            scope=current_scope(),
            start_date=parsed_start,
            end_date=parsed_end,
            product_id=product_id,
            warehouse_id=warehouse_id,
        )
