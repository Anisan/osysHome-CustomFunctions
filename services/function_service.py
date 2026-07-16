"""CustomFunction persistence, validation, and runtime helpers."""

from __future__ import annotations

import ast
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import delete, or_

from app.core.lib.execute import execute_and_capture_output
from app.core.lib.object import runCustomFunctionTest
from app.core.main.CustomFunctionRegistry import custom_function_registry
from app.core.models.CustomFunctions import CustomFunction
from app.database import get_now_to_utc, row2dict, session_scope
from app.logging_config import getLogger

_logger = getLogger("custom_functions.service")

WRITABLE_FIELDS = ("name", "description", "code", "test_code", "active", "order")
READONLY_FIELDS = ("id", "exported_symbols", "has_error", "compile_error", "updated")


def _format_dt(value) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.isoformat(sep=" ", timespec="seconds")
    return str(value)


def function_to_dict(row: CustomFunction) -> Dict[str, Any]:
    data = row2dict(row)
    errors = custom_function_registry.get_compile_errors()
    data["has_error"] = row.name in errors
    if row.name in errors:
        data["compile_error"] = errors[row.name]
    data["exported_symbols"] = sorted(custom_function_registry.get_exported_symbols(row.name))
    updated = _format_dt(row.updated)
    if updated:
        data["updated"] = updated
    return data


def resolve_function(session, entity_id) -> Optional[CustomFunction]:
    text = str(entity_id or "").strip()
    if not text:
        return None
    if text.isdigit():
        row = session.query(CustomFunction).filter(CustomFunction.id == int(text)).one_or_none()
        if row is not None:
            return row
    return session.query(CustomFunction).filter(CustomFunction.name == text).one_or_none()


def get_function(entity_id) -> CustomFunction:
    with session_scope() as session:
        row = resolve_function(session, entity_id)
        if row is None:
            raise ValueError(f"CustomFunction not found: {entity_id}")
        return row


def list_functions(
    query: str = None,
    limit: int = 100,
    active_only: Optional[bool] = None,
) -> List[dict]:
    limit = max(1, min(int(limit or 100), 5000))
    with session_scope() as session:
        q = session.query(CustomFunction)
        if active_only:
            q = q.filter(CustomFunction.active.is_(True))
        if query:
            like = f"%{query}%"
            q = q.filter(or_(CustomFunction.name.ilike(like), CustomFunction.description.ilike(like)))
        rows = q.order_by(CustomFunction.order, CustomFunction.name).limit(limit).all()
        return [function_to_dict(row) for row in rows]


def validate_function_code(code: str, name: str = "__validate__", active: bool = True) -> dict:
    text = str(code or "")
    if not text.strip():
        return {"ok": False, "errors": [{"field": "code", "message": "required"}]}
    try:
        ast.parse(text)
    except SyntaxError as ex:
        return {"ok": False, "errors": [{"field": "code", "message": f"syntax error: {ex}"}]}
    ok, err, _bindings = custom_function_registry.validate_exported_symbols(name, text, active=active)
    if not ok:
        return {"ok": False, "errors": [{"field": "code", "message": err or "validation failed"}]}
    return {"ok": True, "errors": []}


def _reload_function(name: str, code: str, active: bool) -> None:
    ok, err, bindings = custom_function_registry.validate_exported_symbols(name, code, active=active)
    if not ok:
        raise ValueError(err or "CustomFunction validation failed")
    if not custom_function_registry.reload(name, precompiled=bindings if active else None):
        errors = custom_function_registry.get_compile_errors()
        raise ValueError(errors.get(name, "Reload failed"))


def save_function(payload: dict, entity_id=None) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")

    clean_payload = dict(payload)
    for field in READONLY_FIELDS:
        clean_payload.pop(field, None)

    with session_scope() as session:
        if entity_id not in (None, ""):
            row = resolve_function(session, entity_id)
            if row is None:
                raise ValueError(f"CustomFunction not found: {entity_id}")
        else:
            name = str(clean_payload.get("name") or "").strip()
            if not name:
                raise ValueError("name is required")
            row = session.query(CustomFunction).filter(CustomFunction.name == name).one_or_none()
            if row is None:
                row = CustomFunction()
                row.name = name
                session.add(row)

        if "description" in clean_payload:
            row.description = clean_payload.get("description")
        if "code" in clean_payload:
            row.code = clean_payload.get("code") or ""
        if "test_code" in clean_payload:
            row.test_code = clean_payload.get("test_code") or ""
        if "active" in clean_payload:
            row.active = bool(clean_payload.get("active"))
        if "order" in clean_payload and clean_payload["order"] is not None:
            row.order = int(clean_payload["order"])
        if entity_id in (None, "") and "name" in clean_payload:
            row.name = str(clean_payload.get("name") or "").strip() or row.name

        code = row.code or ""
        try:
            ast.parse(code)
        except SyntaxError as ex:
            raise ValueError(f"Syntax error in function code: {ex}") from ex

        row.updated = get_now_to_utc()
        session.commit()
        session.refresh(row)
        _reload_function(row.name, code, bool(row.active))
        return function_to_dict(row)


def delete_function(entity_id) -> bool:
    with session_scope() as session:
        row = resolve_function(session, entity_id)
        if row is None:
            raise ValueError(f"CustomFunction not found: {entity_id}")
        name = row.name
        session.execute(delete(CustomFunction).where(CustomFunction.id == row.id))
        session.commit()
    custom_function_registry.reload(name)
    return True


def run_test_dry(test_code: str, params=None) -> dict:
    text = str(test_code or "").strip()
    if not text:
        raise ValueError("test_code is required for dry-run")
    variables = {"params": params, "logger": _logger}
    output, error = execute_and_capture_output(
        text,
        variables,
        code_filename="<CustomFunction:MCP dry-run>",
        method_context={"source": "CustomFunctions.mcp"},
    )
    return {"ok": not error, "output": output, "error": error}


def run_test(name: str, test_code=None, params=None) -> dict:
    output, success = runCustomFunctionTest(name, test_code=test_code, params=params)
    result = {"ok": bool(success), "output": output}
    if not success:
        result["error"] = output
    return result


def list_runtime_symbols() -> List[dict]:
    items = []
    for entry in custom_function_registry.get_intelli_cache():
        if not isinstance(entry, dict):
            continue
        items.append(
            {
                "name": entry.get("name"),
                "signature": entry.get("signature"),
                "module": entry.get("module"),
                "doc": entry.get("doc"),
            }
        )
    return items


def reload_all() -> dict:
    custom_function_registry.reload_all()
    return {"errors": custom_function_registry.get_compile_errors()}
