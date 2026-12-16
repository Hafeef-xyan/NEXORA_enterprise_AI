from typing import Any

from mcp.server.mcpserver import MCPServer

from app.mcp.tools.common import (
    handle_tool_validation,
    parse_date,
    validate_date_range,
)
from app.mcp.scope import current_scope
from app.services import operations_service


def register_operations_tools(mcp: MCPServer) -> None:

    @mcp.tool()
    @handle_tool_validation
    def get_procurement_summary(
        start_date: str,
        end_date: str,
        branch_id: int | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        """
        Summarize purchase order count and procurement value
        within a date range.

        Optionally filter by branch and purchase order status.
        """

        parsed_start = parse_date(start_date)
        parsed_end = parse_date(end_date)

        validate_date_range(parsed_start, parsed_end)

        if branch_id is not None and branch_id <= 0:
            raise ValueError("branch_id must be positive")

        return operations_service.get_procurement_summary(
            scope=current_scope(),
            start_date=parsed_start,
            end_date=parsed_end,
            branch_id=branch_id,
            status=status,
        )

    @mcp.tool()
    @handle_tool_validation
    def get_purchase_order_details(
        purchase_order_id: int,
    ) -> dict[str, Any]:
        """
        Retrieve purchase order details, including vendor,
        branch, products, quantities and unit costs.
        """

        if purchase_order_id <= 0:
            raise ValueError(
                "purchase_order_id must be positive"
            )

        return operations_service.get_purchase_order_details(
            scope=current_scope(),
            purchase_order_id=purchase_order_id
        )

    @mcp.tool()
    @handle_tool_validation
    def get_vendor_procurement_summary(
        start_date: str,
        end_date: str,
        branch_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        Compare vendors based on purchase order count,
        procurement value and branch coverage.

        Optionally filter by branch.
        """

        parsed_start = parse_date(start_date)
        parsed_end = parse_date(end_date)

        validate_date_range(parsed_start, parsed_end)

        if branch_id is not None and branch_id <= 0:
            raise ValueError("branch_id must be positive")

        return operations_service.get_vendor_procurement_summary(
            scope=current_scope(),
            start_date=parsed_start,
            end_date=parsed_end,
            branch_id=branch_id,
        )

    @mcp.tool()
    @handle_tool_validation
    def get_production_summary(
        start_date: str,
        end_date: str,
        warehouse_id: int | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        """
        Summarize production orders and planned quantities.

        The date range filters production orders by start_date.
        Optionally filter by warehouse and production status.
        """

        parsed_start = parse_date(start_date)
        parsed_end = parse_date(end_date)

        validate_date_range(parsed_start, parsed_end)

        if warehouse_id is not None and warehouse_id <= 0:
            raise ValueError("warehouse_id must be positive")

        return operations_service.get_production_summary(
            scope=current_scope(),
            start_date=parsed_start,
            end_date=parsed_end,
            warehouse_id=warehouse_id,
            status=status,
        )

    @mcp.tool()
    @handle_tool_validation
    def get_production_order_details(
        production_order_id: int,
    ) -> dict[str, Any]:
        """
        Retrieve a production order, its product,
        warehouse, branch and production routing details.
        """

        if production_order_id <= 0:
            raise ValueError(
                "production_order_id must be positive"
            )

        return operations_service.get_production_order_details(
            scope=current_scope(),
            production_order_id=production_order_id
        )
