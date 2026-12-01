
from datetime import date
from typing import Any

from mcp.server.mcpserver import MCPServer
from app.services import finance_service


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


def register_finance_tools(mcp: MCPServer) -> None:

    @mcp.tool()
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

        parsed_start = _parse_date(start_date)
        parsed_end = _parse_date(end_date)

        _validate_date_range(parsed_start, parsed_end)

        if account_id is not None and account_id <= 0:
            raise ValueError("account_id must be positive")

        return finance_service.get_account_activity(
            start_date=parsed_start,
            end_date=parsed_end,
            account_id=account_id,
        )

    @mcp.tool()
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

        parsed_start = _parse_date(start_date)
        parsed_end = _parse_date(end_date)

        _validate_date_range(parsed_start, parsed_end)

        if branch_id is not None and branch_id <= 0:
            raise ValueError("branch_id must be positive")

        return finance_service.get_invoice_summary(
            start_date=parsed_start,
            end_date=parsed_end,
            branch_id=branch_id,
            status=status,
        )

    @mcp.tool()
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

        parsed_start = _parse_date(start_date)
        parsed_end = _parse_date(end_date)

        _validate_date_range(parsed_start, parsed_end)

        if branch_id is not None and branch_id <= 0:
            raise ValueError("branch_id must be positive")

        return finance_service.get_bill_summary(
            start_date=parsed_start,
            end_date=parsed_end,
            branch_id=branch_id,
            status=status,
        )

    @mcp.tool()
    def get_payment_summary(
        start_date: str,
        end_date: str,
        branch_id: int | None = None,
    ) -> dict[str, Any]:
        """
        Summarize incoming customer payments and
        outgoing vendor payments within a date range.
        """

        parsed_start = _parse_date(start_date)
        parsed_end = _parse_date(end_date)

        _validate_date_range(parsed_start, parsed_end)

        if branch_id is not None and branch_id <= 0:
            raise ValueError("branch_id must be positive")

        return finance_service.get_payment_summary(
            start_date=parsed_start,
            end_date=parsed_end,
            branch_id=branch_id,
        )

    @mcp.tool()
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
            entry_id=entry_id
        )
