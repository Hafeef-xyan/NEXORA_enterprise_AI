import json
import logging
import operator
import time
from collections.abc import Sequence
from datetime import date, datetime
from functools import reduce
from typing import Any

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool, ToolException
from pydantic import BaseModel, Field, create_model, model_validator

from app.auth.branch_access import BranchScope
from app.auth.rbac import PII_READ, domain_permission
from app.core.config import settings
from app.core.metrics import GUARDRAIL_TRIGGERS, TOOL_CALLS, TOOL_DURATION
from app.mcp.client import MCPClient
from app.mcp.policy import (
    ACCESS_DENIED_MESSAGE,
    DOMAIN_TOOL_NAMES,
    is_access_denial,
)
from app.mcp.policy import mask_pii as _mask_pii
from app.mcp.scope import SCOPE_META_KEY
from app.services import audit_service

logger = logging.getLogger(__name__)

# Key in RunnableConfig["configurable"] holding the trusted caller.
# The domain agent puts it there from graph state; the model cannot
# set it, and it is not part of any tool's argument schema.
USER_CONFIG_KEY = "nexora_user"
CONVERSATION_CONFIG_KEY = "nexora_conversation_id"

# Tool lists, contact-detail masking and the denial message are shared
# with the HTTP MCP server (app/mcp/policy.py), so both enforce the
# same rules.
SALES_TOOL_NAMES = set(DOMAIN_TOOL_NAMES["sales"])
FINANCE_TOOL_NAMES = set(DOMAIN_TOOL_NAMES["finance"])
OPERATIONS_TOOL_NAMES = set(DOMAIN_TOOL_NAMES["operations"])
INVENTORY_TOOL_NAMES = set(DOMAIN_TOOL_NAMES["inventory"])
HR_TOOL_NAMES = set(DOMAIN_TOOL_NAMES["hr"])

_PRIMITIVE_TYPES: dict[str, Any] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "object": dict[str, Any],
    "null": type(None),
}


def _schema_type_to_python(
    definition: dict[str, Any],
    defs: dict[str, Any] | None = None,
) -> Any:
    """Resolve a JSON Schema field definition (including anyOf/oneOf/array) to a Python type."""
    defs = defs or {}

    if "$ref" in definition:
        ref_name = definition["$ref"].rsplit("/", 1)[-1]
        if ref_name in defs:
            return _schema_type_to_python(defs[ref_name], defs)
        return Any

    for union_key in ("anyOf", "oneOf"):
        variants = definition.get(union_key)
        if isinstance(variants, list) and variants:
            resolved = [
                _schema_type_to_python(variant, defs)
                for variant in variants
                if isinstance(variant, dict)
            ]
            if resolved:
                return reduce(operator.or_, resolved)

    json_type = definition.get("type")

    if isinstance(json_type, list) and json_type:
        resolved = [_schema_type_to_python({"type": item}, defs) for item in json_type]
        return reduce(operator.or_, resolved)

    if json_type == "array":
        items = definition.get("items")
        if isinstance(items, dict):
            item_type = _schema_type_to_python(items, defs)
            return list[item_type]  # type: ignore[valid-type]  # built at run time
        return list[Any]

    if isinstance(json_type, str):
        return _PRIMITIVE_TYPES.get(json_type, Any)

    return Any


def _make_json_safe(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()

    if isinstance(value, dict):
        return {key: _make_json_safe(item) for key, item in value.items()}

    if isinstance(value, list):
        return [_make_json_safe(item) for item in value]

    return value


# What small models write when they mean "no filter": "*", "all", ...
WILDCARDS = frozenset({"*", "all", "any", "none", "null", "n/a", "na", "everything", ""})


def is_wildcard(value: Any) -> bool:
    return isinstance(value, str) and value.strip().lower() in WILDCARDS


class ToolArgs(BaseModel):
    """Base of every tool's arguments.

    A wildcard in an optional argument means "no filter", so it is left
    out and the tool uses its default: everything the user may see.
    Without this, qwen3:8b passes branch_name="*" or limit="all",
    the call fails, and it retries with small variations until the
    loop guard stops it, losing the answer. Required arguments keep
    their value, so a missing required value still fails clearly.
    """

    @model_validator(mode="before")
    @classmethod
    def _drop_wildcards(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        return {
            key: value
            for key, value in data.items()
            if not (
                key in cls.model_fields
                and not cls.model_fields[key].is_required()
                and is_wildcard(value)
            )
        }


def _make_args_schema(tool_name: str, input_schema: dict[str, Any]):
    properties = input_schema.get("properties", {})
    required = set(input_schema.get("required", []))
    defs = input_schema.get("$defs") or input_schema.get("definitions") or {}

    fields: dict[str, tuple[Any, Any]] = {}

    for field_name, definition in properties.items():
        field_type = _schema_type_to_python(definition, defs)
        description = definition.get("description", "")

        if field_name in required:
            fields[field_name] = (
                field_type,
                Field(..., description=description),
            )
        elif "default" in definition:
            default_value = definition["default"]
            if default_value is None:
                field_type = field_type | None
            fields[field_name] = (
                field_type,
                Field(
                    default=default_value,
                    description=description,
                ),
            )
        else:
            fields[field_name] = (
                field_type | None,
                Field(default=None, description=description),
            )

    return create_model(  # type: ignore[call-overload]  # fields built at run time
        f"{tool_name.title().replace('_', '')}Args",
        __base__=ToolArgs,
        **fields,
    )


def _mcp_result_to_value(result: Any) -> Any:
    """Return structured MCP output when available, otherwise its text."""
    if result.is_error:
        details = "\n".join(item.text for item in result.content if hasattr(item, "text"))
        raise ToolException(details or "MCP tool execution failed")

    structured = getattr(result, "structured_content", None)
    if structured is not None:
        return structured

    text_parts = [item.text for item in result.content if hasattr(item, "text")]

    return "\n".join(text_parts)


def _limit_tool_output(value: Any) -> Any:
    """Cut tool results longer than TOOL_OUTPUT_MAX_CHARS.

    A large result (for example a full warehouse listing) can overflow
    the model's context window and makes small models write very long
    answers. Short results pass through unchanged.
    """
    limit = settings.TOOL_OUTPUT_MAX_CHARS

    text = value if isinstance(value, str) else json.dumps(value, default=str, ensure_ascii=False)

    if len(text) <= limit:
        return value

    return (
        text[:limit] + f"\n\n[TRUNCATED: {len(text) - limit} more characters were "
        "cut from this tool result. The data above is partial. In your "
        "answer, tell the user the list is partial and summarise what "
        "is shown. Do not mention tools, truncation or limits.]"
    )


def _make_mcp_tool_coroutine(
    mcp_client: MCPClient,
    target_tool_name: str,
    domain: str,
):
    """Bind an MCP tool call into an async coroutine.

    This is the last access check before data leaves the database:

    - the caller comes from the run config, not from model arguments;
    - no caller, or a caller without the domain permission, is
      refused (fail closed);
    - the caller's branch scope goes with the call as request metadata,
      and the tool's SQL applies it; a missing scope is refused;
    - contact details are masked unless the caller has pii:read;
    - every call, allowed or denied, is written to the audit log.
    """

    required = domain_permission(domain)

    async def call_mcp_tool(config: RunnableConfig, **arguments: Any) -> Any:
        configurable = (config or {}).get("configurable") or {}
        user = configurable.get(USER_CONFIG_KEY) or {}
        permissions = set(user.get("permissions") or [])
        audit_detail = {
            "domain": domain,
            "arguments": _make_json_safe(arguments),
            "conversation_id": configurable.get(CONVERSATION_CONFIG_KEY),
        }

        if not user.get("user_id") or required not in permissions:
            await audit_service.audit_event(
                action="tool_call",
                status=audit_service.DENIED,
                user=user or None,
                resource=target_tool_name,
                detail={**audit_detail, "required_permission": required},
            )
            raise ToolException(ACCESS_DENIED_MESSAGE)

        try:
            scope = BranchScope.from_claim(user.get("branch_scope"))
        except ValueError:
            await audit_service.audit_event(
                action="tool_call",
                status=audit_service.DENIED,
                user=user,
                resource=target_tool_name,
                detail={**audit_detail, "reason": "no branch scope"},
            )
            raise ToolException(ACCESS_DENIED_MESSAGE) from None

        audit_detail["branch_scope"] = scope.to_claim()
        started = time.perf_counter()

        try:
            result = await mcp_client.call_tool(
                target_tool_name,
                _make_json_safe(arguments),
                meta={SCOPE_META_KEY: scope.to_claim()},
            )
            value = _mcp_result_to_value(result)
        except Exception as exc:
            _observe_tool(target_tool_name, "denied" if is_access_denial(exc) else "error", started)
            await audit_service.audit_event(
                action="tool_call",
                status=audit_service.DENIED if is_access_denial(exc) else audit_service.FAILURE,
                user=user,
                resource=target_tool_name,
                detail={
                    **audit_detail,
                    "error": f"{type(exc).__name__}: {exc}",
                    "duration_ms": round((time.perf_counter() - started) * 1000),
                },
            )
            raise

        _observe_tool(target_tool_name, "ok", started)
        if PII_READ not in permissions:
            masked = _mask_pii(value)
            if masked != value:
                GUARDRAIL_TRIGGERS.labels(guardrail="tool_result_masked").inc()
            value = masked

        await audit_service.audit_event(
            action="tool_call",
            status=audit_service.SUCCESS,
            user=user,
            resource=target_tool_name,
            detail={
                **audit_detail,
                "duration_ms": round((time.perf_counter() - started) * 1000),
                "pii_masked": PII_READ not in permissions,
            },
        )

        return _limit_tool_output(value)

    return call_mcp_tool


def _observe_tool(tool: str, outcome: str, started: float) -> None:
    TOOL_CALLS.labels(tool, outcome).inc()
    TOOL_DURATION.labels(tool).observe(time.perf_counter() - started)


async def _build_domain_tools(
    mcp_client: MCPClient,
    allowed_tool_names: set[str],
    domain: str,
    discovered_tools: Sequence[Any] | None = None,
) -> list[StructuredTool]:
    """Convert approved MCP tools for one domain into LangChain StructuredTools."""
    if discovered_tools is None:
        discovered_tools = await mcp_client.list_tools()

    langchain_tools: list[StructuredTool] = []

    for mcp_tool in discovered_tools:
        if mcp_tool.name not in allowed_tool_names:
            continue

        args_schema = _make_args_schema(
            mcp_tool.name,
            mcp_tool.input_schema,
        )

        langchain_tools.append(
            StructuredTool.from_function(
                name=mcp_tool.name,
                description=mcp_tool.description or mcp_tool.name,
                args_schema=args_schema,
                coroutine=_make_mcp_tool_coroutine(
                    mcp_client,
                    mcp_tool.name,
                    domain,
                ),
            )
        )

    missing = allowed_tool_names - {tool.name for tool in langchain_tools}
    if missing:
        raise RuntimeError(f"{domain.title()} MCP tools were not discovered: {sorted(missing)}")

    return langchain_tools


async def build_all_domain_tools(
    mcp_client: MCPClient,
) -> dict[str, list[StructuredTool]]:
    """Discover MCP tools once and partition them across all business domains."""
    discovered_tools = await mcp_client.list_tools()

    return {
        domain: await _build_domain_tools(
            mcp_client=mcp_client,
            allowed_tool_names=set(tool_names),
            domain=domain,
            discovered_tools=discovered_tools,
        )
        for domain, tool_names in DOMAIN_TOOL_NAMES.items()
    }


async def build_sales_tools(mcp_client: MCPClient) -> list[StructuredTool]:
    """Discover MCP tools and expose only approved Sales tools to LangChain."""
    return await _build_domain_tools(
        mcp_client=mcp_client,
        allowed_tool_names=SALES_TOOL_NAMES,
        domain="sales",
    )


async def build_finance_tools(
    mcp_client: MCPClient,
) -> list[StructuredTool]:
    """Discover MCP tools and expose only approved Finance tools to LangChain."""
    return await _build_domain_tools(
        mcp_client=mcp_client,
        allowed_tool_names=FINANCE_TOOL_NAMES,
        domain="finance",
    )


async def build_operations_tools(
    mcp_client: MCPClient,
) -> list[StructuredTool]:
    """Discover MCP tools and expose only approved Operations tools to LangChain."""
    return await _build_domain_tools(
        mcp_client=mcp_client,
        allowed_tool_names=OPERATIONS_TOOL_NAMES,
        domain="operations",
    )


async def build_inventory_tools(
    mcp_client: MCPClient,
) -> list[StructuredTool]:
    """Discover MCP tools and expose only approved Inventory tools to LangChain."""
    return await _build_domain_tools(
        mcp_client=mcp_client,
        allowed_tool_names=INVENTORY_TOOL_NAMES,
        domain="inventory",
    )
