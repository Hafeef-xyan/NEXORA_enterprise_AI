"""Roles and permissions.

Roles come from the ERP users.role column. Each role maps to a fixed
set of permissions here, in one place. Permissions are checked in
code at several layers; the language model never decides access:

1. API        - endpoints require a permission (FastAPI dependency).
2. Supervisor - agents the user may not use are removed from the
                routing plan before anything runs.
3. Graph      - the agent worker refuses a domain the user lacks.
4. Tools      - every MCP tool call checks the caller's permission
                and hides personal data without pii:read. A call
                without a user context is refused (fail closed).

An unknown role gets no permissions.
"""

# Domain data, one per data agent. domain_permission() maps each
# supervisor agent (including "knowledge") to its permission.
SALES_READ = "sales:read"
FINANCE_READ = "finance:read"
OPERATIONS_READ = "operations:read"
INVENTORY_READ = "inventory:read"
# Headcount, payroll, attendance and hiring: salaries included.
HR_READ = "hr:read"

# Company documents through RAG. knowledge:read opens the knowledge
# agent and company-wide documents; department documents also need
# that department's data permission (see app/rag/access.py).
KNOWLEDGE_READ = "knowledge:read"
# Documents in folders not yet classified (administrators only).
KNOWLEDGE_RESTRICTED = "knowledge:restricted"

# Customer and vendor contact details (email, phone) in tool results.
PII_READ = "pii:read"

# Raw table browser (/api/data) and the audit log.
DATA_READ = "data:read"
AUDIT_READ = "audit:read"
# The Users screen: invite people, disable sign-in, set access levels.
USERS_MANAGE = "users:manage"
# Add and edit employees, and record who left. HR's alone: administrators
# decide who gets access, so nobody can both create a person and let
# them in.
EMPLOYEES_MANAGE = "employees:manage"
# Record a sale: order, stock, invoice and accounts, and cancel one the
# day it was recorded. The sales team's alone.
SALES_RECORD = "sales:record"
# Refund a recorded sale. Finance's alone, so whoever sells can't also
# send the money back (Refunds SOP).
SALES_REFUND = "sales:refund"
# Upload company documents for search, and remove uploaded ones.
DOCUMENTS_MANAGE = "documents:manage"

ALL_PERMISSIONS = frozenset(
    {
        SALES_READ,
        FINANCE_READ,
        OPERATIONS_READ,
        INVENTORY_READ,
        HR_READ,
        KNOWLEDGE_READ,
        KNOWLEDGE_RESTRICTED,
        PII_READ,
        DATA_READ,
        AUDIT_READ,
        USERS_MANAGE,
        EMPLOYEES_MANAGE,
        SALES_RECORD,
        SALES_REFUND,
        DOCUMENTS_MANAGE,
    }
)

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    # IT administrators run the platform, but don't enter business records.
    "admin": ALL_PERMISSIONS - {EMPLOYEES_MANAGE, SALES_RECORD, SALES_REFUND},
    # Sales: record sales, their own numbers, stock to answer customers,
    # contacts.
    "sales": frozenset({SALES_READ, SALES_RECORD, INVENTORY_READ, KNOWLEDGE_READ, PII_READ}),
    # Finance: the books, sales figures for revenue, and refunds.
    "fin": frozenset({FINANCE_READ, SALES_READ, SALES_REFUND, KNOWLEDGE_READ}),
    # Warehouse operations: production, procurement and stock.
    "ops": frozenset({OPERATIONS_READ, INVENTORY_READ, KNOWLEDGE_READ}),
    # Procurement: purchase orders, vendor contacts and stock.
    "buyer": frozenset({OPERATIONS_READ, INVENTORY_READ, KNOWLEDGE_READ, PII_READ}),
    # Customer service: order lookups and customer contacts.
    "cs": frozenset({SALES_READ, KNOWLEDGE_READ, PII_READ}),
    # HR: their people data (salaries included), the employee records
    # themselves, and company documents.
    "hr": frozenset({HR_READ, EMPLOYEES_MANAGE, KNOWLEDGE_READ}),
}

# users.role of someone HR added, until an administrator chooses one.
# Not in ROLE_PERMISSIONS, so it grants nothing.
NO_ROLE = "none"

# The usual role of someone in each ERP department: what the Users screen
# offers first for a new hire. IT has none on purpose, so making someone
# an administrator is always a deliberate choice.
DEPARTMENT_ROLES = {
    "Sales": "sales",
    "Finance": "fin",
    "Human Resources": "hr",
    "Procurement": "buyer",
    "Warehouse Operations": "ops",
    "Customer Service": "cs",
}


def permissions_for_role(role: str | None) -> frozenset[str]:
    """Permissions of a role; an unknown or missing role gets none."""

    return ROLE_PERMISSIONS.get((role or "").strip().lower(), frozenset())


def domain_permission(domain: str) -> str:
    """The permission needed to use a domain agent and its tools."""

    return f"{domain}:read"
