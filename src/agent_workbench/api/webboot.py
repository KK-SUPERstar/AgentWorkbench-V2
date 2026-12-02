"""Local web hosting: SPA static files, bootstrap token, and request guards.

This module is transport-only. It never touches the runtime, scheduler or the
database; it only decides whether a local browser request may be served and how
the built SPA is delivered.

Security model (web mode):
- only loopback Host headers are accepted (defeats DNS rebinding);
- a present Origin must be the exact same origin as the Host header;
- cross-site browser requests are rejected before routing;
- the SPA entry page is the only unauthenticated response and it carries the
  per-process access token; REST and WS keep their existing token checks.

UI routes such as ``/groups`` and ``/tasks`` collide with REST paths. A browser
navigation sends ``Accept: text/html`` while ``fetch`` sends JSON, so the SPA is
served only for HTML navigations. This makes deep links refresh-safe without
renaming any backend route.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import string
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from starlette.staticfiles import StaticFiles

DEFAULT_ALLOWED_HOSTS = ("127.0.0.1", "localhost", "[::1]")
UI_ROOTS = (
    "/workbench",
    "/groups",
    "/topology",
    "/tasks",
    "/supervision",
    "/memory",
    "/settings",
)
MAX_BROWSE_DIRS = 500
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


# ------------------------------------------------------------------ host/origin


def _split_host(value: str) -> tuple[str, int | None] | None:
    """Parse a Host header; returns (normalized hostname, port) or None."""
    raw = (value or "").strip().lower()
    if not raw or "@" in raw:
        return None
    if raw.startswith("["):
        end = raw.find("]")
        if end < 0:
            return None
        host = raw[: end + 1]
        rest = raw[end + 1:]
        if rest and not rest.startswith(":"):
            return None
        port_text = rest[1:] if rest else ""
    else:
        if raw.count(":") > 1:
            return None
        host, _, port_text = raw.partition(":")
    if port_text and (not port_text.isdigit() or not 0 < int(port_text) < 65536):
        return None
    normalized = host.strip("[]")
    return normalized, int(port_text) if port_text else None


def _origin_parts(origin: str) -> tuple[str, int] | None:
    if not origin or origin == "null":
        return None
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return None
    if parsed.scheme not in ("http", "https") or parsed.username or parsed.password:
        return None
    if not parsed.hostname:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    if port is None:
        port = 443 if parsed.scheme == "https" else 80
    return parsed.hostname.lower().strip("[]"), port


def validate_local_headers(headers: Mapping[str, str], allowed_hosts: tuple[str, ...]) -> str | None:
    """Return a rejection reason, or None when Host/Origin are local and same-origin."""
    allowed = {host.strip("[]").lower() for host in allowed_hosts}
    host = _split_host(headers.get("host") or "")
    if host is None:
        return "invalid_host"
    hostname, host_port = host
    if hostname not in allowed:
        return "host_not_allowed"
    if (headers.get("sec-fetch-site") or "").lower() == "cross-site":
        return "cross_site"
    origin = headers.get("origin")
    if origin:
        parts = _origin_parts(origin)
        if parts is None:
            return "invalid_origin"
        origin_host, origin_port = parts
        effective_host_port = host_port if host_port is not None else 80
        if origin_host != hostname or origin_port != effective_host_port:
            return "origin_mismatch"
    return None


# -------------------------------------------------------------------- fs browse


def browse_roots() -> list[dict[str, str]]:
    roots: list[dict[str, str]] = []

    def add(name: str, path: Path) -> None:
        text = str(path)
        if text and all(item["path"].casefold() != text.casefold() for item in roots):
            roots.append({"name": name, "path": text})

    add("主目录", Path.home())
    if os.name == "nt":
        drives = list(os.listdrives()) if hasattr(os, "listdrives") else []
        if not drives:
            drives = [f"{letter}:\\" for letter in string.ascii_uppercase if Path(f"{letter}:\\").exists()]
        for drive in drives:
            add(drive.rstrip("\\") or drive, Path(drive))
    else:
        add("根目录", Path("/"))
    add("当前工程", Path.cwd())
    return roots


def resolve_browse_dir(raw: str) -> Path:
    value = (raw or "").strip()
    if not value:
        raise ValueError("目录路径不能为空")
    if "\x00" in value:
        raise ValueError("目录路径包含非法字符")
    if value.startswith(("\\\\", "//")):
        raise ValueError("不允许浏览 UNC/网络共享路径")
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise ValueError("目录路径必须是绝对路径")
    try:
        resolved = path.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ValueError("目录不存在或不可访问") from exc
    if not resolved.is_dir():
        raise ValueError("路径不是目录")
    return resolved


def browse_dirs(raw: str) -> dict[str, Any]:
    resolved = resolve_browse_dir(raw)
    items: list[dict[str, str]] = []
    truncated = False
    try:
        with os.scandir(resolved) as entries:
            for entry in entries:
                try:
                    if not entry.is_dir():
                        continue
                except OSError:
                    continue
                items.append({"name": entry.name, "path": str(Path(entry.path))})
                if len(items) > MAX_BROWSE_DIRS:
                    truncated = True
                    break
    except OSError as exc:
        raise ValueError("目录不可读") from exc
    items.sort(key=lambda item: item["name"].casefold())
    if truncated:
        items = items[:MAX_BROWSE_DIRS]
    parent = str(resolved.parent) if resolved.parent != resolved else None
    return {
        "path": str(resolved),
        "parent": parent,
        "items": items,
        "truncated": truncated,
    }


# ---------------------------------------------------------------- html delivery


def _bootstrap_script(token: str, version: str, mode: str = "web") -> tuple[str, str]:
    payload = {"token": token, "version": version, "mode": mode}
    serialized = json.dumps(payload, ensure_ascii=True, separators=(",", ":"))
    source = f"window.__AW_BOOTSTRAP__={serialized};"
    return source, f"<script>{source}</script>"


def _content_security_policy(script_source: str) -> str:
    digest = base64.b64encode(hashlib.sha256(script_source.encode("utf-8")).digest()).decode("ascii")
    return (
        "default-src 'self'; "
        f"script-src 'self' 'sha256-{digest}'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; "
        "font-src 'self' data:; "
        "connect-src 'self' ws: wss:; "
        "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    )


def render_index(index_html: str, token: str, version: str) -> tuple[str, dict[str, str]]:
    source, script = _bootstrap_script(token, version)
    if "</head>" in index_html:
        rendered = index_html.replace("</head>", f"    {script}\n  </head>", 1)
    else:
        rendered = f"{script}\n{index_html}"
    headers = {
        **SECURITY_HEADERS,
        "Content-Security-Policy": _content_security_policy(source),
        "Cache-Control": "no-store",
    }
    return rendered, headers


def _wants_html(accept: str | None) -> bool:
    value = (accept or "").lower()
    return "text/html" in value or "application/xhtml+xml" in value


def _is_ui_path(path: str) -> bool:
    if path == "/":
        return True
    return any(path == root or path.startswith(f"{root}/") for root in UI_ROOTS)


def _forbidden(reason: str) -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content={"error": {"code": "forbidden_origin", "message": f"request rejected: {reason}", "trace_id": None}},
        headers={**SECURITY_HEADERS, "Cache-Control": "no-store"},
    )


def install_web_ui(
    app: FastAPI,
    state: Any,
    dist_dir: str | Path,
    allowed_hosts: tuple[str, ...] = DEFAULT_ALLOWED_HOSTS,
) -> None:
    """Serve the built SPA at ``/`` and protect the whole app with local checks."""
    dist = Path(dist_dir).expanduser().resolve()
    index_path = dist / "index.html"
    assets_dir = dist / "assets"
    if not index_path.is_file():
        raise RuntimeError(f"web build not found: {index_path}")
    if not assets_dir.is_dir():
        raise RuntimeError(f"web assets not found: {assets_dir}")

    state.web_mode = True
    state.allowed_hosts = tuple(allowed_hosts)
    state.web_dist = str(dist)
    rendered_index, index_headers = render_index(
        index_path.read_text(encoding="utf-8"),
        str(state.token),
        str(getattr(state, "version", "0.1.0")),
    )
    app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="web-assets")

    @app.middleware("http")
    async def web_guard(request: Request, call_next):  # noqa: ANN001
        rejection = validate_local_headers(request.headers, tuple(allowed_hosts))
        if rejection:
            try:
                state.log.write("comm", "web_rejected", level="warn", reason=rejection, path=request.url.path)
            except Exception:
                pass
            return _forbidden(rejection)
        if (
            request.method in ("GET", "HEAD")
            and _is_ui_path(request.url.path)
            and _wants_html(request.headers.get("accept"))
        ):
            if request.method == "HEAD":
                return Response(status_code=200, media_type="text/html", headers=index_headers)
            return HTMLResponse(content=rendered_index, headers=index_headers)
        response = await call_next(request)
        for key, value in SECURITY_HEADERS.items():
            response.headers.setdefault(key, value)
        return response
