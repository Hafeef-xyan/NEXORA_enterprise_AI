from datetime import date
from typing import Any

from mcp.server.mcpserver import MCPServer

from app.services import sales_service


def _parse_date(value: str) -> date:
    """
    Convert an ISO date string (YYYY-MM-DD) to a date.
    """
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(
            "Date must use YYYY-MM-DD format"
        ) from exc


def register_sales_tools(mcp: MCPServer) -> None:

    @mcp.tool()
    def get_branch_revenue(
        start_date: str,
        end_date: str,
        branch_id: int | None = None,
        branch_name: str | None = None,
    ) -> dict[str, Any]:
        """
        Get revenue and order count for one branch within a date range.

        Provide exactly one of branch_id or branch_name.
        branch_name may be a full branch name or a unique partial name.
        Dates must use YYYY-MM-DD format.
        """

        parsed_start = _parse_date(start_date)
        parsed_end = _parse_date(end_date)

        return sales_service.get_branch_revenue(
            branch_id=branch_id,
            branch_name=branch_name,
            start_date=parsed_start,
            end_date=parsed_end,
        )

    @mcp.tool()
    def get_sales_summary(
        start_date: str | None = None,
        end_date: str | None = None,
        branch_id: int | None = None,
    ) -> dict[str, Any]:
        """
        Get sales metrics.

        Optionally filter by a date range and branch.
        If dates are provided, both dates are required.
        """

        parsed_start = (
            _parse_date(start_date)
            if start_date is not None
            else None
        )

        parsed_end = (
            _parse_date(end_date)
            if end_date is not None
            else None
        )

        return sales_service.get_sales_summary(
            start_date=parsed_start,
            end_date=parsed_end,
            branch_id=branch_id,
        )


    @mcp.tool()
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
            order_id=order_id,
        )


    @mcp.tool()
    def get_top_selling_products(
        start_date: str | None = None,
        end_date: str | None = None,
        branch_id: int | None = None,
        limit: int = 10,
    ) -> dict[str, Any]:
        """
        Get top-selling products ranked by units sold.

        Optionally filter by date range and branch.
        Dates must use YYYY-MM-DD format.
        Limit must be between 1 and 100.
        """

        parsed_start = (
            _parse_date(start_date)
            if start_date is not None
            else None
        )

        parsed_end = (
            _parse_date(end_date)
            if end_date is not None
            else None
        )

        if branch_id is not None and branch_id <= 0:
            raise ValueError("branch_id must be positive")

        return sales_service.get_top_selling_products(
            start_date=parsed_start,
            end_date=parsed_end,
            branch_id=branch_id,
            limit=limit,
        )


    @mcp.tool()
    def compare_branch_sales(
        start_date: str,
        end_date: str,
        branch_names: str | None = None,
    ) -> dict[str, Any]:
        """
            Compare revenue and order counts for branches within a date range.

            Pass branch_names when the user names specific branches.
            Each name may be a full name or a unique partial name.
            Omit branch_names to compare all branches.
            Dates must use YYYY-MM-DD format.
        """

        parsed_start = _parse_date(start_date)
        parsed_end = _parse_date(end_date)

        parsed_branch_names = None

        if branch_names:
            parsed_branch_names = [
                name.strip()
                for name in branch_names.split(",")
                if name.strip()
            ]

        return sales_service.compare_branch_sales(
            start_date=parsed_start,
            end_date=parsed_end,
            branch_names=parsed_branch_names,
        )