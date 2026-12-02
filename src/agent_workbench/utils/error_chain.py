"""异常链渲染：保留根因且不泄露凭据。

Pydantic AI wraps transport failures in ModelConnectionError; the wrapper
message alone cannot distinguish DNS, TLS and a dropped response.
"""
from __future__ import annotations

from agent_workbench.utils.redact import redact


def exception_chain(exc: BaseException, limit: int = 5) -> str:
    parts: list[str] = []
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and len(parts) < limit and id(current) not in seen:
        seen.add(id(current))
        parts.append(f"{type(current).__name__}: {current}")
        current = current.__cause__ or current.__context__
    return redact(" <- ".join(parts))
