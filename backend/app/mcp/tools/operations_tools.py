
from datetime import date
from typing import Any

from mcp.server.mcpserver import MCPServer
from app.services import operations_service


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


def register_operations_tools(mcp: MCPServer) -> None:

    @mcp.tool()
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

        parsed_start = _parse_date(start_date)
        parsed_end = _parse_date(end_date)

        _validate_date_range(parsed_start, parsed_end)

        if branch_id is not None and branch_id <= 0:
            raise ValueError("branch_id must be positive")

        return operations_service.get_procurement_summary(
            start_date=parsed_start,
            end_date=parsed_end,
            branch_id=branch_id,
            status=status,
        )

    @mcp.tool()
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
            purchase_order_id=purchase_order_id
        )

    @mcp.tool()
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

        parsed_start = _parse_date(start_date)
        parsed_end = _parse_date(end_date)

        _validate_date_range(parsed_start, parsed_end)

        if branch_id is not None and branch_id <= 0:
            raise ValueError("branch_id must be positive")

        return operations_service.get_vendor_procurement_summary(
            start_date=parsed_start,
            end_date=parsed_end,
            branch_id=branch_id,
        )

    @mcp.tool()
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

        parsed_start = _parse_date(start_date)
        parsed_end = _parse_date(end_date)

        _validate_date_range(parsed_start, parsed_end)

        if warehouse_id is not None and warehouse_id <= 0:
            raise ValueError("warehouse_id must be positive")

        return operations_service.get_production_summary(
            start_date=parsed_start,
            end_date=parsed_end,
            warehouse_id=warehouse_id,
            status=status,
        )

    @mcp.tool()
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
            production_order_id=production_order_id
        )
