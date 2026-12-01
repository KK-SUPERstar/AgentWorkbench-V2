"""JSON serialization helpers for the REST/WS layer.

The backend is built on dataclasses, ``str``-valued enums and raw SQLite rows.
The API must never leak Python objects to FastAPI, so every payload passes
through :func:`to_jsonable`.
"""

from __future__ import annotations

import dataclasses
import enum
import sqlite3
from typing import Any


def to_jsonable(value: Any) -> Any:
    """Recursively convert backend values into JSON-safe primitives."""
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, enum.Enum):
        return value.value
    if isinstance(value, sqlite3.Row):
        return {key: to_jsonable(value[key]) for key in value.keys()}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {field.name: to_jsonable(getattr(value, field.name)) for field in dataclasses.fields(value)}
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    if hasattr(value, "__dict__"):
        return {k: to_jsonable(v) for k, v in vars(value).items() if not k.startswith("_")}
    return str(value)


def items(payload: Any) -> dict[str, Any]:
    """Wrap a list result in the documented ``{items,total}`` envelope."""
    data = to_jsonable(payload)
    if not isinstance(data, list):
        data = [data]
    return {"items": data, "total": len(data)}