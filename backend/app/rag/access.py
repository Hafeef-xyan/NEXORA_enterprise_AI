"""Who may read which company documents.

Every chunk stores, in real table columns, the permission needed to
read it (required_permission). Retrieval filters on that column inside
the SQL query, for both the vector and the full-text search, so a
document the user may not read is never fetched, ranked or shown to
the model.

Access is decided per knowledge-base folder (category):

- internal:   company-wide policies. Anyone with knowledge:read.
- department: a department's procedures. Requires that department's
              data permission (for example finance:read), so people
              who work with a domain's data can read its procedures.
- restricted: anything not classified below. Requires
              knowledge:restricted (administrators only) until someone
              classifies the folder. New folders fail closed.

Changing this policy changes the stored chunks on the next ingestion
run, because the policy is part of each document's fingerprint.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.auth.rbac import (
    FINANCE_READ,
    INVENTORY_READ,
    KNOWLEDGE_READ,
    KNOWLEDGE_RESTRICTED,
    OPERATIONS_READ,
    SALES_READ,
)


INTERNAL = "internal"
DEPARTMENT = "department"
RESTRICTED = "restricted"


@dataclass(frozen=True)
class DocumentAccess:
    department: str | None
    access_level: str
    required_permission: str


_INTERNAL = DocumentAccess(None, INTERNAL, KNOWLEDGE_READ)

CATEGORY_ACCESS: dict[str, DocumentAccess] = {
    # Policies every employee must be able to read.
    "company": _INTERNAL,
    "employee_handbook": _INTERNAL,
    "hr": DocumentAccess("hr", INTERNAL, KNOWLEDGE_READ),
    "it": DocumentAccess("it", INTERNAL, KNOWLEDGE_READ),
    # Department procedures.
    "finance": DocumentAccess("finance", DEPARTMENT, FINANCE_READ),
    "sales": DocumentAccess("sales", DEPARTMENT, SALES_READ),
    "inventory": DocumentAccess("inventory", DEPARTMENT, INVENTORY_READ),
    "procurement": DocumentAccess(
        "procurement",
        DEPARTMENT,
        OPERATIONS_READ,
    ),
}

_UNCLASSIFIED = DocumentAccess(None, RESTRICTED, KNOWLEDGE_RESTRICTED)


def access_for_category(category: str | None) -> DocumentAccess:
    """Access rule for a folder. Unknown folders are restricted."""

    return CATEGORY_ACCESS.get((category or "").strip().lower(), _UNCLASSIFIED)


def readable_folders(permissions: Iterable[str]) -> list[dict[str, str]]:
    """The classified folders these permissions may read, for the
    screen to describe. Retrieval enforces access on its own."""

    held = set(permissions)
    return [
        {
            "folder": folder,
            "access_level": rule.access_level,
            "required_permission": rule.required_permission,
        }
        for folder, rule in CATEGORY_ACCESS.items()
        if rule.required_permission in held
    ]


def retrieval_filter(permissions: Iterable[str]) -> dict | None:
    """Vector store filter limiting results to readable chunks.

    None means the user can read nothing: callers must then skip the
    search instead of searching without a filter.
    """

    allowed = sorted(set(permissions))

    if not allowed:
        return None

    return {"required_permission": {"$in": allowed}}
