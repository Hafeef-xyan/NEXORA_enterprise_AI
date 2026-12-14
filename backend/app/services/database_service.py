from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import Column, select
from sqlalchemy.orm import Session

from app.database.tables import tables


# Sensitive fields that must not be exposed through the generic API
RESTRICTED_COLUMNS = {
    "users": {"password_hash"},
}


# Internal tables that the generic data API must never expose:
# conversations and LangGraph checkpoints hold users' chat history,
# and the vector table holds raw document chunks.
HIDDEN_TABLES = {
    "checkpoints",
    "checkpoint_blobs",
    "checkpoint_writes",
    "checkpoint_migrations",
    "nexora_document_chunks",
    # Alembic's record of the schema version, not business data.
    "alembic_version",
}
HIDDEN_TABLE_PREFIXES = ("app_",)


def _is_hidden(table_name: str) -> bool:
    return table_name in HIDDEN_TABLES or table_name.startswith(
        HIDDEN_TABLE_PREFIXES
    )


_TYPE_NAMES = {
    str: "text",
    bool: "true or false",
    int: "a whole number",
    float: "a number",
    Decimal: "a number",
    date: "a date (YYYY-MM-DD)",
    datetime: "a date and time (YYYY-MM-DDTHH:MM:SS)",
}


def coerce_filter_value(column: Column, value: Any) -> Any:
    """The filter value as the column's own type.

    Filters arrive as JSON, which has no dates and often carries
    numbers as text. Compared as is, "2016-08-25" against a date
    column (or "5" against an integer one) fails in the database;
    converted here, it matches, and a value that cannot be converted
    is the caller's error (ValueError, a 400), not a server error.
    """

    if value is None:
        return None

    try:
        python_type = column.type.python_type
    except NotImplementedError:
        return value

    try:
        if python_type is bool:
            if isinstance(value, bool):
                return value
            if isinstance(value, str) and value.strip().lower() in {"true", "false"}:
                return value.strip().lower() == "true"
            raise ValueError
        # true/false, objects and lists never equal a text, number or date.
        if isinstance(value, (bool, dict, list)):
            raise ValueError
        if python_type is datetime:
            return datetime.fromisoformat(str(value).strip())
        if python_type is date:
            return date.fromisoformat(str(value).strip())
        if python_type is int:
            if isinstance(value, float) and not value.is_integer():
                raise ValueError
            return int(value.strip()) if isinstance(value, str) else int(value)
        if python_type is Decimal:
            return Decimal(str(value).strip())
        if python_type is float:
            return float(value)
        if python_type is str:
            return str(value)
    except (ValueError, TypeError, InvalidOperation):
        expected = _TYPE_NAMES.get(python_type, python_type.__name__)
        raise ValueError(f"Filter value for {column.name} must be {expected}") from None

    return value


def get_available_tables():
    return [name for name in tables.keys() if not _is_hidden(name)]


def get_table_records(
    db: Session,
    table_name: str,
    columns: list[str] | None = None,
    filters: dict | None = None,
    limit: int = 50,
    offset: int = 0
):

    # Validate table
    if table_name not in tables or _is_hidden(table_name):
        raise ValueError("Table does not exist")

    table = tables[table_name]

    # Get allowed columns
    restricted = RESTRICTED_COLUMNS.get(table_name, set())

    allowed_columns = [
        column.name
        for column in table.columns
        if column.name not in restricted
    ]

    # Select requested columns
    if columns:
        invalid_columns = set(columns) - set(allowed_columns)

        if invalid_columns:
            raise ValueError(
                f"Invalid or restricted columns: {invalid_columns}"
            )

        selected_columns = [
            table.c[column_name]
            for column_name in columns
        ]

    else:
        selected_columns = [
            table.c[column_name]
            for column_name in allowed_columns
        ]

    query = select(*selected_columns)

    # Apply equality filters
    if filters:
        for column_name, value in filters.items():

            if column_name not in allowed_columns:
                raise ValueError(
                    f"Invalid or restricted filter column: {column_name}"
                )

            column = table.c[column_name]
            query = query.where(
                column == coerce_filter_value(column, value)
            )

    # Pagination
    query = (
        query
        .order_by(list(table.primary_key.columns)[0])
        .limit(limit)
        .offset(offset)
    )

    result = db.execute(query)

    return [
        dict(row)
        for row in result.mappings().all()
    ]