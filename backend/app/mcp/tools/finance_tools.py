from typing import Any

from mcp.server.mcpserver import MCPServer

from app.mcp.tools.common import (
    handle_tool_validation,
    parse_date,
    validate_date_range,
)
from app.mcp.scope import current_scope
from app.services import finance_service


def register_finance_tools(mcp: MCPServer) -> None:

    @mcp.tool()
    @handle_tool_validation
    def get_account_activity(
        start_date: str,
        end_date: str,
        account_id: int | None = None,
    ) -> list[dict[str, Any]]:
        """
        Get debit and credit activity for chart of accounts
        within a specified date range.

        Optionally filter by account ID.
        """

        parsed_start = parse_date(start_date)
        parsed_end = parse_date(end_date)

        validate_date_range(parsed_start, parsed_end)

        if account_id is not None and account_id <= 0:
            raise ValueError("account_id must be positive")

        return finance_service.get_account_activity(
            scope=current_scope(),
            start_date=parsed_start,
            end_date=parsed_end,
            account_id=account_id,
        )

    @mcp.tool()
    @handle_tool_validation
    def get_invoice_summary(
        start_date: str,
        end_date: str,
        branch_id: int | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        """
        Summarize customer invoices, received payments,
        and outstanding amounts within a date range.

        Optionally filter by branch and invoice status.
        """

        parsed_start = parse_date(start_date)
        parsed_end = parse_date(end_date)

        validate_date_range(parsed_start, parsed_end)

        if branch_id is not None and branch_id <= 0:
            raise ValueError("branch_id must be positive")

        return finance_service.get_invoice_summary(
            scope=current_scope(),
            start_date=parsed_start,
            end_date=parsed_end,
            branch_id=branch_id,
            status=status,
        )

    @mcp.tool()
    @handle_tool_validation
    def get_bill_summary(
        start_date: str,
        end_date: str,
        branch_id: int | None = None,
        status: str | None = None,
    ) -> dict[str, Any]:
        """
        Summarize vendor bills, paid amounts,
        and outstanding payables within a date range.

        Optionally filter by branch and bill status.
        """

        parsed_start = parse_date(start_date)
        parsed_end = parse_date(end_date)

        validate_date_range(parsed_start, parsed_end)

        if branch_id is not None and branch_id <= 0:
            raise ValueError("branch_id must be positive")

        return finance_service.get_bill_summary(
            scope=current_scope(),
            start_date=parsed_start,
            end_date=parsed_end,
            branch_id=branch_id,
            status=status,
        )

    @mcp.tool()
    @handle_tool_validation
    def get_payment_summary(
        start_date: str,
        end_date: str,
        branch_id: int | None = None,
    ) -> dict[str, Any]:
        """
        Summarize incoming customer payments and
        outgoing vendor payments within a date range.
        """

        parsed_start = parse_date(start_date)
        parsed_end = parse_date(end_date)

        validate_date_range(parsed_start, parsed_end)

        if branch_id is not None and branch_id <= 0:
            raise ValueError("branch_id must be positive")

        return finance_service.get_payment_summary(
            scope=current_scope(),
            start_date=parsed_start,
            end_date=parsed_end,
            branch_id=branch_id,
        )

    @mcp.tool()
    @handle_tool_validation
    def get_journal_entry_details(
        entry_id: int,
    ) -> dict[str, Any]:
        """
        Retrieve a journal entry, its journal information,
        account-level debit and credit items, and balance check.
        """

        if entry_id <= 0:
            raise ValueError("entry_id must be positive")

        return finance_service.get_journal_entry_details(
            scope=current_scope(),
            entry_id=entry_id
        )
