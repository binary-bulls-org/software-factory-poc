"""Agent result contracts: loading, validation and the envelope.

A contract file `.software_factory/schemas/<agent>.json` has two keys:
- `schema`: the JSON Schema of what the model returns, `{"status", "summary", "result"}`. It is passed to
  Claude Code as is (`--json-schema`) and shown to Hermes in the prompt, so it stays simple: every field of
  `result` is optional here.
- `required_by_status`: for each status, the `result` fields it must have. Checked here, after the schema.

The validator supports only the keywords the contracts use (see SUPPORTED_KEYWORDS), so the runner needs
no extra package. A contract that uses another keyword is rejected instead of being half-checked.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from factorylib import SCHEMA_VERSION

SCHEMAS_DIR = Path(__file__).resolve().parents[2] / "schemas"

SUPPORTED_KEYWORDS = {
    "type", "enum", "required", "properties", "additionalProperties", "items",
    "minLength", "minItems", "description", "title",
}

_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "boolean": bool,
    "null": type(None),
}


class ContractError(Exception):
    """The agent's output does not match its contract."""


def contract_path(agent: str, schemas_dir: Path = SCHEMAS_DIR) -> Path:
    return schemas_dir / f"{agent}.json"


def load_contract(agent: str, schemas_dir: Path = SCHEMAS_DIR) -> dict | None:
    """The agent's contract, or None when the agent has no contract (text mode)."""
    path = contract_path(agent, schemas_dir)
    if not path.is_file():
        return None
    contract = json.loads(path.read_text(encoding="utf-8"))
    unsupported = sorted(unsupported_keywords(contract["schema"]))
    if unsupported:
        raise ValueError(f"{path}: unsupported schema keywords {unsupported}")
    statuses = set(contract["schema"]["properties"]["status"]["enum"])
    if set(contract["required_by_status"]) != statuses:
        raise ValueError(f"{path}: required_by_status must list exactly the statuses {sorted(statuses)}")
    return contract


def unsupported_keywords(schema: dict) -> set[str]:
    found = set(schema) - SUPPORTED_KEYWORDS
    for sub in (schema.get("properties") or {}).values():
        found |= unsupported_keywords(sub)
    if isinstance(schema.get("items"), dict):
        found |= unsupported_keywords(schema["items"])
    return found


def _is_type(value, name: str) -> bool:
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, _TYPES[name])


def schema_errors(value, schema: dict, path: str = "$") -> list[str]:
    """All the places where `value` does not match `schema` (empty when it matches)."""
    types = schema.get("type")
    if types is not None:
        names = types if isinstance(types, list) else [types]
        if not any(_is_type(value, name) for name in names):
            return [f"{path}: expected {' or '.join(names)}, got {type(value).__name__}"]
    errors = []
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} is not one of {schema['enum']}")
    if isinstance(value, str) and len(value.strip()) < schema.get("minLength", 0):
        errors.append(f"{path}: must not be empty")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path}: needs at least {schema['minItems']} item(s)")
        if isinstance(schema.get("items"), dict):
            for index, item in enumerate(value):
                errors += schema_errors(item, schema["items"], f"{path}[{index}]")
    if isinstance(value, dict):
        properties = schema.get("properties") or {}
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required field '{key}'")
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in properties:
                    errors.append(f"{path}: unexpected field '{key}'")
        for key, sub in properties.items():
            if key in value:
                errors += schema_errors(value[key], sub, f"{path}.{key}")
    return errors


def validate(output, contract: dict) -> None:
    """Raise ContractError when the model's output does not match the contract."""
    errors = schema_errors(output, contract["schema"])
    if not errors:
        status = output["status"]
        result = output.get("result") or {}
        for key in contract["required_by_status"][status]:
            if key not in result:
                errors.append(f"$.result: status '{status}' needs the field '{key}'")
    if errors:
        raise ContractError("; ".join(errors))


def envelope(agent: str, backend: str, output: dict) -> dict:
    """The stored result: the model's output plus the fields the model must not choose."""
    return {
        "schema": SCHEMA_VERSION,
        "agent": agent,
        "backend": backend,
        "status": output["status"],
        "summary": output["summary"].strip(),
        "result": copy.deepcopy(output.get("result") or {}),
    }


def load_result(path: Path) -> dict:
    """Read a result file written by run_agent.py."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != SCHEMA_VERSION or not data.get("agent"):
        raise ValueError(f"{path} is not a {SCHEMA_VERSION} result")
    return data
