from typing import Any

from mcp.server.mcpserver import MCPServer

from app.mcp.tools.common import (
    handle_tool_validation,
    parse_date,
    validate_date_range,
)
from app.mcp.scope import current_scope
from app.services import sales_service


def register_sales_tools(mcp: MCPServer) -> None:

    @mcp.tool()
    @handle_tool_validation
    def get_branch_revenue(
        start_date: str,
        end_date: str,
        branch_name: str,
    ) -> dict[str, Any]:
        """
        Get revenue and order count for one branch within a date range.

        branch_name may be a full branch name or a unique partial name.
        Dates must use YYYY-MM-DD format.
        """

        if not branch_name or not branch_name.strip():
            raise ValueError("branch_name must not be empty")

        parsed_start = parse_date(start_date)
        parsed_end = parse_date(end_date)
        validate_date_range(parsed_start, parsed_end)

        return sales_service.get_branch_revenue(
            scope=current_scope(),
            branch_name=branch_name.strip(),
            start_date=parsed_start,
            end_date=parsed_end,
        )

    @mcp.tool()
    @handle_tool_validation
    def get_sales_summary(
        start_date: str | None = None,
        end_date: str | None = None,
        branch_name: str | None = None,
    ) -> dict[str, Any]:
        """
        Get sales metrics.

        Optionally filter by a date range and branch_name.
        If dates are provided, both start_date and end_date are required.
        branch_name may be a full name or a unique partial name.
        If branch_name is omitted, return metrics for all branches.
        Dates must use YYYY-MM-DD format.
        """

        parsed_start = (
            parse_date(start_date) if start_date is not None else None
        )
        parsed_end = (
            parse_date(end_date) if end_date is not None else None
        )

        if parsed_start and parsed_end:
            validate_date_range(parsed_start, parsed_end)

        return sales_service.get_sales_summary(
            scope=current_scope(),
            start_date=parsed_start,
            end_date=parsed_end,
            branch_name=branch_name.strip() if branch_name else None,
        )

    @mcp.tool()
    @handle_tool_validation
    def get_order_details(
        order_id: int,
    ) -> dict[str, Any]:
        """
        Retrieve complete details of a sales order.

        Includes order status, date, branch, customer,
        and products purchased.
        """

        if order_id <= 0:
            raise ValueError("order_id must be positive")

        return sales_service.get_order_details(
            scope=current_scope(),
            order_id=order_id,
        )

    @mcp.tool()
    @handle_tool_validation
    def get_top_selling_products(
        start_date: str | None = None,
        end_date: str | None = None,
        branch_name: str | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """
        Get top-selling products ranked by units sold.

        Optionally filter by date range and branch_name.
        Dates must use YYYY-MM-DD format.
        Limit must be between 1 and 100.
        """

        parsed_start = (
            parse_date(start_date) if start_date is not None else None
        )
        parsed_end = (
            parse_date(end_date) if end_date is not None else None
        )

        if parsed_start and parsed_end:
            validate_date_range(parsed_start, parsed_end)

        return sales_service.get_top_selling_products(
            scope=current_scope(),
            start_date=parsed_start,
            end_date=parsed_end,
            branch_name=branch_name.strip() if branch_name else None,
            limit=limit,
        )

    @mcp.tool()
    @handle_tool_validation
    def compare_branch_sales(
        start_date: str,
        end_date: str,
        branch_names: str | None = None,
    ) -> dict[str, Any]:
        """
        Compare revenue and order counts for branches within a date range.

        Pass branch_names as a comma-separated list when the user names
        specific branches. Each name may be a full name or a unique
        partial name. Omit branch_names to compare all branches.
        Dates must use YYYY-MM-DD format.
        """

        parsed_start = parse_date(start_date)
        parsed_end = parse_date(end_date)
        validate_date_range(parsed_start, parsed_end)

        parsed_branch_names = None

        if branch_names:
            parsed_branch_names = [
                name.strip()
                for name in branch_names.split(",")
                if name.strip()
            ]

        return sales_service.compare_branch_sales(
            scope=current_scope(),
            start_date=parsed_start,
            end_date=parsed_end,
            branch_names=parsed_branch_names,
        )
