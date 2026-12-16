import json
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import client_ip, require_permission
from app.auth.context import UserContext
from app.auth.rbac import DATA_READ
from app.database.connection import get_db
from app.services import audit_service
from app.services.database_service import (
    get_available_tables,
    get_table_records
)


logger = logging.getLogger(__name__)

# The audit log's resource column holds at most this many characters.
_RESOURCE_MAX = 255

# Raw table browser: administrators only (data:read). It returns rows
# without field masking, so it is never open to regular roles.
# One shared dependency, so FastAPI runs the check once per request.
# Raw tables mix every branch's rows, so they need access to all
# branches as well as data:read.
require_data_read = require_permission(DATA_READ, all_branches=True)

router = APIRouter(
    prefix="/data",
    tags=["Database"],
    dependencies=[Depends(require_data_read)],
)


@router.get("/tables")
def list_tables():

    return {
        "count": len(get_available_tables()),
        "tables": get_available_tables()
    }


@router.get("/{table_name}")
def retrieve_table_data(
    request: Request,
    table_name: str,
    columns: str | None = None,
    filters: str | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: UserContext = Depends(require_data_read),
):

    selected_columns = (
        [column.strip() for column in columns.split(",")]
        if columns else None
    )
    parsed_filters: Any = None

    def record(status: str, outcome: dict[str, Any]) -> None:
        # Every read is audited, refused ones too: a probe for a hidden
        # table or a restricted column is worth seeing in the log.
        audit_service.record_event(
            action="data_read",
            status=status,
            user=user,
            resource=table_name[:_RESOURCE_MAX],
            detail={
                "columns": selected_columns,
                # As sent, when it was not valid JSON.
                "filters": parsed_filters if parsed_filters is not None else filters,
                "limit": limit,
                "offset": offset,
                **outcome,
            },
            ip_address=client_ip(request),
        )

    try:
        parsed_filters = json.loads(filters) if filters else None

        if parsed_filters is not None and not isinstance(parsed_filters, dict):
            raise ValueError("Filters must be a JSON object")

        records = get_table_records(
            db=db,
            table_name=table_name,
            columns=selected_columns,
            filters=parsed_filters,
            limit=limit,
            offset=offset
        )

    except ValueError as error:
        record(audit_service.FAILURE, {"error": str(error)})
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    except Exception:
        logger.exception("Could not read table %s", table_name[:_RESOURCE_MAX])
        # The public message only: the cause is in the server log.
        record(audit_service.FAILURE, {"error": "Unable to retrieve database records"})
        raise HTTPException(
            status_code=500,
            detail="Unable to retrieve database records"
        )

    record(audit_service.SUCCESS, {"rows": len(records)})

    return {
        "table": table_name,
        "count": len(records),
        "data": records
    }
