"""Pydantic models as Groq strict structured output.

In strict mode Groq only lets the model write JSON that fits the schema,
so a routing decision is always readable. The schema must list every
field as required and allow no others, which rules out open maps such as
`agent_tasks: dict[Domain, str]`. A map whose keys are a fixed set is
sent as one nullable field per key, and the nulls are dropped again
before the answer is validated.
"""

import json
from collections.abc import Callable
from typing import Any

from langchain_core.messages import BaseMessage
from pydantic import BaseModel

# Labels Groq doesn't need: they only cost tokens.
_DROPPED = {"title", "default"}


def _nullable(schema: dict[str, Any]) -> dict[str, Any]:
    return {"anyOf": [schema, {"type": "null"}]}


def _is_map(schema: dict[str, Any]) -> bool:
    return schema.get("type") == "object" and "properties" not in schema


def _strict(schema: dict[str, Any]) -> dict[str, Any]:
    if _is_map(schema):
        keys = schema.get("propertyNames", {}).get("enum")
        values = schema.get("additionalProperties")
        if not keys or not isinstance(values, dict):
            raise ValueError("Strict output needs a map with a fixed set of keys.")
        fields = {key: _nullable(_strict(values)) for key in keys}
    elif schema.get("type") == "object":
        fields = {name: _strict(field) for name, field in schema["properties"].items()}
    else:
        strict = {key: value for key, value in schema.items() if key not in _DROPPED}
        if "items" in strict:
            strict["items"] = _strict(strict["items"])
        if "anyOf" in strict:
            strict["anyOf"] = [_strict(option) for option in strict["anyOf"]]
        return strict

    result = {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }
    if "description" in schema:
        result["description"] = schema["description"]
    return result


def response_format(model: type[BaseModel]) -> dict[str, Any]:
    """The `response_format` that makes Groq answer in this model's shape."""

    schema = model.model_json_schema()
    if "$defs" in schema:
        raise ValueError(f"{model.__name__}: nested models are not supported in strict output.")
    return {
        "type": "json_schema",
        "json_schema": {"name": model.__name__, "strict": True, "schema": _strict(schema)},
    }


def parser[Model: BaseModel](model: type[Model]) -> Callable[[BaseMessage], Model]:
    """Reads the model's JSON answer; raises ValidationError if it doesn't fit."""

    maps = [
        name for name, field in model.model_json_schema()["properties"].items() if _is_map(field)
    ]

    def parse(message: BaseMessage) -> Model:
        text = message.text
        if not maps:
            return model.model_validate_json(text)
        try:
            data = json.loads(text)
        except ValueError:
            # Raises the ValidationError that callers retry on.
            return model.model_validate_json(text)
        if isinstance(data, dict):
            for name in maps:
                if isinstance(data.get(name), dict):
                    data[name] = {k: v for k, v in data[name].items() if v is not None}
        return model.model_validate(data)

    return parse
