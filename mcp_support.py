"""MCP integration helpers for CustomFunctions plugin."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Tuple

from app.core.lib.mcp_contract import (
    build_plugin_mcp_descriptors,
    revision_from_datetime,
    revision_from_dict,
    validate_entity_payload,
)
from app.core.main.CustomFunctionRegistry import custom_function_registry
from app.core.models.CustomFunctions import CustomFunction
from app.database import session_scope

from plugins.CustomFunctions.services import function_service

PLUGIN_NAME = "CustomFunctions"
FUNCTIONS = "functions"
METHOD_USAGE_SPEC_URI = f"osys://plugin/{PLUGIN_NAME}/method_usage/spec"
METHOD_USAGE_PROMPT = "osys_customfunctions_method_usage"
_ENTITY_AUTHORING_PROMPT = "osys_customfunctions_entity_authoring"

_FUNCTION_WRITABLE_FIELDS = function_service.WRITABLE_FIELDS
_FUNCTION_READONLY_FIELDS = function_service.READONLY_FIELDS
_CODE_CONTEXT = [
    "getProperty",
    "setProperty",
    "callMethod",
    "callPluginFunction",
    "say",
    "logger",
]
_TEST_CODE_CONTEXT = ["params", "logger"]

_PLUGIN_NOTES = [
    "CustomFunction stores Python module code with top-level def exports.",
    "Active functions inject exported names into object methods, Scheduler tasks, and runCode without module prefix.",
    "Example in a method: send_telegram_message(chat_id, text) — not telegram_helpers.send_telegram_message(...).",
    "Each exported symbol must be unique across all active CustomFunctions.",
    "Names starting with _ are not exported.",
    "Field order controls load order when resolving symbol ownership (lower first).",
    "Use validate_entity_code before upsert; use run_test or run_entity_dry to execute test_code.",
    "Inactive CustomFunctions are kept in DB but removed from runtime immediately.",
    "Read-only fields in list/get: exported_symbols, has_error, compile_error, updated.",
    "HTTP API mirror: /api/custom-functions (list, CRUD, reload, test).",
]


def method_usage_spec_text() -> str:
    doc_path = Path(__file__).resolve().parent / "docs" / "index.ru.md"
    if doc_path.is_file():
        return doc_path.read_text(encoding="utf-8")
    return (
        "# CustomFunctions — использование в методах\n\n"
        "Активные CustomFunction экспортируют `def` верхнего уровня в общий runtime.\n"
        "В коде методов объектов, задач Scheduler и runCode вызывайте их **без префикса**:\n\n"
        "```python\nsend_telegram_message(chat_id, \"alert\")\n```\n\n"
        "Доступны те же helpers, что и в методах: getProperty, setProperty, callMethod, "
        "callPluginFunction, say, logger и др.\n"
    )


def mcp_capabilities() -> dict:
    return {
        "mcp_version": 1,
        "entities": True,
        "config_schema": False,
        "notes": list(_PLUGIN_NOTES),
        "collections": [
            {
                "id": FUNCTIONS,
                "title": "Custom Functions",
                "binding_mode": "none",
                "writable": True,
                "has_code": True,
                "list_filters": ["query", "active_only"],
                "default_sort": "order asc, name asc",
                "writable_fields": list(_FUNCTION_WRITABLE_FIELDS),
                "description": (
                    "Shared Python helpers for object methods and automations. "
                    "Top-level def names become callable without module prefix."
                ),
            },
        ],
        "operations": [
            "reload_all",
            "run_test",
            "list_runtime_symbols",
        ],
        "operation_schemas": {
            "reload_all": {
                "description": "Reload all active CustomFunctions from database into runtime",
                "params": {"type": "object", "properties": {}},
            },
            "run_test": {
                "description": "Run saved or override test_code for a CustomFunction",
                "params": {
                    "type": "object",
                    "properties": {
                        "name": {"type": "string", "description": "CustomFunction name"},
                        "test_code": {
                            "type": "string",
                            "description": "Override saved test_code",
                        },
                        "params": {
                            "type": "object",
                            "description": "Value for params variable in test",
                        },
                    },
                    "required": ["name"],
                },
            },
            "list_runtime_symbols": {
                "description": "List exported function names currently available in method runtime",
                "params": {"type": "object", "properties": {}},
            },
        },
    }


def mcp_config_schema() -> dict:
    return {}


def _collection_meta(collection: str) -> dict:
    for item in mcp_capabilities()["collections"]:
        if item["id"] == collection:
            return item
    raise ValueError(f"Unsupported collection: {collection}")


def _merge_function_payload(payload: dict, entity_id=None) -> dict:
    merged = dict(payload or {})
    if entity_id in (None, ""):
        return merged
    try:
        current = mcp_get_entity(FUNCTIONS, entity_id)
    except ValueError:
        return merged
    for field in _FUNCTION_WRITABLE_FIELDS:
        if field not in merged and field in current:
            merged[field] = current[field]
    return merged


def mcp_entity_schema(collection: str) -> dict:
    _collection_meta(collection)
    if collection == FUNCTIONS:
        return {
            "type": "object",
            "description": "CustomFunction module with top-level def exports for method runtime.",
            "properties": {
                "id": {
                    "type": "integer",
                    "readOnly": True,
                    "description": "Database id (set by server on create)",
                },
                "name": {
                    "type": "string",
                    "description": "Unique CustomFunction identifier (record key)",
                },
                "description": {
                    "type": "string",
                    "description": "Shown in editor hover/autocomplete",
                },
                "code": {
                    "type": "string",
                    "description": (
                        "Python module body with top-level def exports. "
                        "Exported names are callable from object methods without prefix."
                    ),
                    "x-code-language": "python",
                    "x-code-context": _CODE_CONTEXT,
                },
                "test_code": {
                    "type": "string",
                    "description": "Optional Python script that calls exported functions (Python 3 syntax)",
                    "x-code-language": "python",
                    "x-code-context": _TEST_CODE_CONTEXT,
                },
                "active": {"type": "boolean", "default": True},
                "order": {"type": "integer", "default": 0},
                "exported_symbols": {
                    "type": "array",
                    "items": {"type": "string"},
                    "readOnly": True,
                },
                "has_error": {"type": "boolean", "readOnly": True},
                "compile_error": {"type": "string", "readOnly": True},
                "updated": {"type": "string", "readOnly": True},
            },
            "required": ["name", "code"],
        }
    raise ValueError(f"Unsupported collection: {collection}")


def mcp_list_entities(
    collection: str,
    query: str = None,
    limit: int = 100,
    active_only: Optional[bool] = None,
) -> List[dict]:
    if collection == FUNCTIONS:
        return function_service.list_functions(query=query, limit=limit, active_only=active_only)
    raise ValueError(f"Unsupported collection: {collection}")


def mcp_get_entity(collection: str, entity_id) -> dict:
    if collection == FUNCTIONS:
        return function_service.function_to_dict(function_service.get_function(entity_id))
    raise ValueError(f"Unsupported collection: {collection}")


def mcp_upsert_entity(collection: str, payload: dict, entity_id=None) -> dict:
    meta = _collection_meta(collection)
    if not meta.get("writable"):
        raise ValueError(f"Collection '{collection}' is read-only")
    if collection != FUNCTIONS:
        raise ValueError(f"Unsupported collection: {collection}")
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")

    clean_payload = dict(payload)
    for field in _FUNCTION_READONLY_FIELDS:
        clean_payload.pop(field, None)

    validation = mcp_validate_entity(collection, clean_payload, entity_id=entity_id)
    if not validation.get("ok"):
        raise ValueError(f"validation failed: {validation}")

    return function_service.save_function(clean_payload, entity_id=entity_id)


def mcp_delete_entity(collection: str, entity_id) -> bool:
    meta = _collection_meta(collection)
    if not meta.get("writable"):
        raise ValueError(f"Collection '{collection}' is read-only")
    if collection == FUNCTIONS:
        return function_service.delete_function(entity_id)
    raise ValueError(f"Unsupported collection: {collection}")


def mcp_validate_entity_code(collection: str, code: str) -> dict:
    if collection != FUNCTIONS:
        raise ValueError(f"Collection '{collection}' does not support code validation")
    return function_service.validate_function_code(code)


def mcp_run_entity_dry(collection: str, code: str, context: dict = None) -> dict:
    if collection != FUNCTIONS:
        raise ValueError(f"Collection '{collection}' does not support dry-run code")
    context = context or {}
    test_code = str(code or context.get("test_code") or "").strip()
    params = context.get("params")
    return function_service.run_test_dry(test_code, params=params)


def mcp_invoke(operation: str, params: dict = None) -> dict:
    params = params or {}
    if operation == "reload_all":
        result = function_service.reload_all()
        return {"ok": True, "operation": operation, **result}
    if operation == "run_test":
        name = str(params.get("name") or "").strip()
        if not name:
            raise ValueError("name is required")
        result = function_service.run_test(
            name,
            test_code=params.get("test_code"),
            params=params.get("params"),
        )
        return {"ok": result.get("ok"), "operation": operation, **result}
    if operation == "list_runtime_symbols":
        return {
            "ok": True,
            "operation": operation,
            "symbols": function_service.list_runtime_symbols(),
        }
    raise ValueError(f"Unsupported operation: {operation}")


def mcp_read_resource(path: str) -> Tuple[str, str]:
    rel = str(path or "").strip().lstrip("/")
    if rel == "method_usage/spec":
        return method_usage_spec_text(), "text/markdown"
    raise ValueError(f"Unsupported resource path: {path}")


def _method_usage_prompt(arguments: dict) -> dict:
    task = str(arguments.get("task") or "").strip()
    if not task:
        raise ValueError("task is required")
    function_name = str(arguments.get("function_name") or "").strip()
    object_name = str(arguments.get("object_name") or "").strip()
    spec_excerpt = method_usage_spec_text()
    if len(spec_excerpt) > 10000:
        spec_excerpt = (
            spec_excerpt[:10000]
            + f"\n\n...(truncated, read full spec via {METHOD_USAGE_SPEC_URI})"
        )
    runtime_hint = ""
    symbols = custom_function_registry.get_intelli_cache()
    if symbols:
        names = sorted({str(item.get("name") or "") for item in symbols if item.get("name")})
        if names:
            runtime_hint = "\nCurrently available in methods: " + ", ".join(names[:40])
            if len(names) > 40:
                runtime_hint += f" ... (+{len(names) - 40} more)"
    prompt_text = (
        "Author or update CustomFunction entries for osysHome.\n"
        f"Task: {task}\n"
        f"CustomFunction name: {function_name or '-'}\n"
        f"Target object (for method examples): {object_name or '-'}\n\n"
        "Important:\n"
        "- Top-level def names become callable in object methods WITHOUT module prefix.\n"
        "- Example in a method: `result = my_helper(getProperty('Sensor.temp'))`\n"
        "- Works in object methods, Scheduler tasks, and runCode.\n"
        "- Only active CustomFunctions are injected into method runtime.\n"
        "- Symbol names must be unique across all active CustomFunctions.\n\n"
        "Workflow:\n"
        f"1. Read resource {METHOD_USAGE_SPEC_URI}\n"
        f"2. Read osys://plugin/{PLUGIN_NAME}/schema/functions\n"
        "3. osys_plugin_validate_entity_code on collection functions\n"
        "4. osys_plugin_upsert_entity on collection functions\n"
        "5. osys_plugin_invoke CustomFunctions run_test (optional)\n"
        "6. Use exported function names directly in osys_method_authoring / method code\n"
        f"{runtime_hint}\n\n"
        "Specification excerpt:\n"
        f"{spec_excerpt}"
    )
    return {"messages": [{"role": "user", "content": {"type": "text", "text": prompt_text}}]}


def _entity_authoring_prompt(arguments: dict) -> dict:
    task = str(arguments.get("task") or "").strip()
    collection = str(arguments.get("collection") or FUNCTIONS).strip()
    if not task:
        raise ValueError("task is required")
    notes_block = "\n".join(f"- {note}" for note in _PLUGIN_NOTES)
    prompt_text = (
        "Create CustomFunctions plugin entity payload by schema.\n"
        f"Plugin: {PLUGIN_NAME}\nCollection: {collection}\nTask: {task}\n\n"
        f"Plugin notes:\n{notes_block}\n\n"
        "Flow: osys_plugin_entity_schema -> validate_entity_code -> validate_entity -> upsert_entity.\n"
        "Optional: run_test or run_entity_dry with test_code.\n"
        "Output fields: name, description, code, test_code (optional), active, order.\n"
        "Code tab: top-level def only. Test tab: Python 3 calls to exported functions.\n"
        f"For method usage patterns read {METHOD_USAGE_SPEC_URI} or prompt {METHOD_USAGE_PROMPT}.\n"
    )
    return {"messages": [{"role": "user", "content": {"type": "text", "text": prompt_text}}]}


def mcp_get_prompt(name: str, arguments: dict = None) -> dict:
    arguments = arguments or {}
    if name == METHOD_USAGE_PROMPT:
        return _method_usage_prompt(arguments)
    if name == _ENTITY_AUTHORING_PROMPT:
        return _entity_authoring_prompt(arguments)
    raise ValueError(f"Unsupported prompt: {name}")


def mcp_descriptors() -> Tuple[list, list, list]:
    tools, resources, prompts = build_plugin_mcp_descriptors(PLUGIN_NAME, mcp_capabilities())
    resources.append(
        {
            "uri": METHOD_USAGE_SPEC_URI,
            "kind": "method_usage_spec",
            "plugin": PLUGIN_NAME,
            "mimeType": "text/markdown",
        }
    )
    prompts.append(
        {
            "name": METHOD_USAGE_PROMPT,
            "plugin": PLUGIN_NAME,
            "description": "Guide for CustomFunctions usable from object method code",
            "arguments": [
                {"name": "task", "required": True},
                {"name": "function_name", "required": False},
                {"name": "object_name", "required": False},
            ],
        }
    )
    return tools, resources, prompts


def mcp_entity_revision(collection: str, entity_id) -> str:
    entity = mcp_get_entity(collection, entity_id)
    if collection == FUNCTIONS:
        updated = revision_from_datetime(entity.get("updated"))
        if updated:
            return updated
        return revision_from_dict(
            entity,
            keys=["id", "name", "description", "code", "test_code", "active", "order"],
        )
    raise ValueError(f"Unsupported collection: {collection}")


def mcp_validate_entity(collection: str, payload: dict, entity_id=None) -> dict:
    if collection != FUNCTIONS:
        raise ValueError(f"Unsupported collection: {collection}")
    if not isinstance(payload, dict):
        return {"ok": False, "errors": [{"field": "_", "message": "payload must be an object"}]}

    merged = _merge_function_payload(payload, entity_id=entity_id)
    schema = mcp_entity_schema(collection)
    result = validate_entity_payload(merged, schema)
    if not result.get("ok"):
        return result

    errors = list(result.get("errors") or [])
    warnings: List[dict] = []

    disallowed = [key for key in payload if key in _FUNCTION_READONLY_FIELDS]
    if disallowed:
        return {
            "ok": False,
            "errors": [{"field": disallowed[0], "message": "field is read-only"}],
        }

    name = str(merged.get("name") or "").strip()
    if entity_id not in (None, ""):
        with session_scope() as session:
            row = function_service.resolve_function(session, entity_id)
            if row is None:
                return {
                    "ok": False,
                    "errors": [{"field": "id", "message": f"CustomFunction not found: {entity_id}"}],
                }
            name = row.name
    elif not name:
        return {"ok": False, "errors": [{"field": "name", "message": "required"}]}
    else:
        with session_scope() as session:
            existing = session.query(CustomFunction).filter(CustomFunction.name == name).one_or_none()
            if existing is not None:
                warnings.append({
                    "field": "name",
                    "message": (
                        f"CustomFunction already exists: {name}; "
                        f"upsert without entity_id will update id={existing.id}"
                    ),
                })

    code = str(merged.get("code") or "")
    if code.strip():
        code_result = function_service.validate_function_code(
            code,
            name=name or "__validate__",
            active=bool(merged.get("active", True)),
        )
        if not code_result.get("ok"):
            for item in code_result.get("errors") or []:
                errors.append(item)

    if entity_id not in (None, "") and not code.strip():
        warnings.append({
            "field": "code",
            "message": "partial update without code skips symbol validation",
        })

    if errors:
        return {"ok": False, "errors": errors, "warnings": warnings}

    response = {"ok": True, "errors": []}
    if warnings:
        response["warnings"] = warnings
    return response
