from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse

from agent_workbench.api.routers import system
from agent_workbench.api.security import make_http_dependency
from agent_workbench.api.webboot import (
    browse_dirs,
    browse_roots,
    install_web_ui,
    render_index,
    resolve_browse_dir,
    validate_local_headers,
)


class _Log:
    def __init__(self) -> None:
        self.rows: list[tuple] = []

    def write(self, *args, **kwargs) -> None:
        self.rows.append((args, kwargs))


def _make_dist(root: Path) -> Path:
    assets = root / "assets"
    assets.mkdir(parents=True)
    (assets / "app.js").write_text("console.log('aw')", encoding="utf-8")
    (root / "index.html").write_text(
        "<!doctype html><html><head><title>AW</title></head><body><div id=\"root\"></div></body></html>",
        encoding="utf-8",
    )
    return root


def _make_app(tmp_path: Path) -> FastAPI:
    state = SimpleNamespace(
        token="test-token",
        version="9.9.9",
        log=_Log(),
        web_mode=False,
        web_dist=None,
        allowed_hosts=(),
        ready=True,
        shutting_down=False,
    )
    app = FastAPI()
    app.state.rt = state
    app.include_router(system.router, dependencies=[Depends(make_http_dependency(state.token))])

    @app.exception_handler(ValueError)
    async def _value_error(_request, exc):  # noqa: ANN001
        return JSONResponse(status_code=400, content={"error": {"code": "invalid_request", "message": str(exc)}})

    install_web_ui(app, state, _make_dist(tmp_path / "dist"), allowed_hosts=("testserver",))
    return app


def test_validate_local_headers_allows_same_origin() -> None:
    assert validate_local_headers({"host": "127.0.0.1:8765"}, ("127.0.0.1",)) is None
    assert (
        validate_local_headers(
            {"host": "127.0.0.1:8765", "origin": "http://127.0.0.1:8765", "sec-fetch-site": "same-origin"},
            ("127.0.0.1",),
        )
        is None
    )


def test_validate_local_headers_rejects_rebinding_and_cross_site() -> None:
    assert validate_local_headers({"host": "evil.example:8765"}, ("127.0.0.1",)) == "host_not_allowed"
    assert validate_local_headers({"host": "127.0.0.1:8765", "origin": "http://127.0.0.1:9999"}, ("127.0.0.1",)) == "origin_mismatch"
    assert validate_local_headers({"host": "127.0.0.1:8765", "origin": "http://localhost:8765"}, ("127.0.0.1",)) == "origin_mismatch"
    assert validate_local_headers({"host": "127.0.0.1:8765", "sec-fetch-site": "cross-site"}, ("127.0.0.1",)) == "cross_site"
    assert validate_local_headers({}, ("127.0.0.1",)) == "invalid_host"
    assert validate_local_headers({"host": "127.0.0.1:8765", "origin": "null"}, ("127.0.0.1",)) == "invalid_origin"


def test_render_index_injects_token_and_hash_csp() -> None:
    rendered, headers = render_index("<html><head></head><body></body></html>", "tok-123", "1.2.3")
    assert "window.__AW_BOOTSTRAP__" in rendered
    assert '"token":"tok-123"' in rendered
    assert "sha256-" in headers["Content-Security-Policy"]
    assert headers["Cache-Control"] == "no-store"
    source = re.search(r"<script>(window\.__AW_BOOTSTRAP__=.*?;)</script>", rendered)
    assert source is not None
    digest = base64.b64encode(hashlib.sha256(source.group(1).encode("utf-8")).digest()).decode("ascii")
    assert f"'sha256-{digest}'" in headers["Content-Security-Policy"]


@pytest.mark.asyncio
async def test_spa_served_for_html_navigation_and_api_left_alone(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        html = await client.get("/", headers={"accept": "text/html"})
        assert html.status_code == 200
        assert "window.__AW_BOOTSTRAP__" in html.text
        assert "test-token" in html.text

        deep_link = await client.get("/groups/group_1", headers={"accept": "text/html,application/xhtml+xml"})
        assert deep_link.status_code == 200
        assert "window.__AW_BOOTSTRAP__" in deep_link.text

        api = await client.get("/groups", headers={"accept": "application/json"})
        assert api.status_code == 404
        assert "window.__AW_BOOTSTRAP__" not in api.text

        asset = await client.get("/assets/app.js")
        assert asset.status_code == 200
        assert asset.text == "console.log('aw')"
        assert asset.headers["x-content-type-options"] == "nosniff"

        rejected = await client.get("/", headers={"accept": "text/html", "host": "evil.example"})
        assert rejected.status_code == 403
        assert rejected.json()["error"]["code"] == "forbidden_origin"


@pytest.mark.asyncio
async def test_fs_browse_requires_token_and_lists_dirs_only(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    workspace = tmp_path / "workspace"
    (workspace / "alpha").mkdir(parents=True)
    (workspace / "beta").mkdir()
    (workspace / "notes.txt").write_text("secret", encoding="utf-8")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        unauthorized = await client.get("/system/fs/dirs", params={"path": str(workspace)})
        assert unauthorized.status_code == 401

        headers = {"authorization": "Bearer test-token", "accept": "application/json"}
        listed = await client.get("/system/fs/dirs", params={"path": str(workspace)}, headers=headers)
        assert listed.status_code == 200
        payload = listed.json()
        assert payload["path"] == str(workspace.resolve())
        assert payload["parent"] == str(workspace.resolve().parent)
        assert [item["name"] for item in payload["items"]] == ["alpha", "beta"]
        assert all("notes" not in item["name"] for item in payload["items"])

        file_path = await client.get("/system/fs/dirs", params={"path": str(workspace / "notes.txt")}, headers=headers)
        assert file_path.status_code == 400
        assert "不是目录" in file_path.json()["error"]["message"]

        roots = await client.get("/system/fs/roots", headers=headers)
        assert roots.status_code == 200
        assert roots.json()["items"]


def test_resolve_browse_dir_rejects_unsafe_paths(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        resolve_browse_dir("relative/dir")
    with pytest.raises(ValueError):
        resolve_browse_dir("\\\\server\\share")
    with pytest.raises(ValueError):
        resolve_browse_dir(str(tmp_path / "missing"))
    file_path = tmp_path / "file.txt"
    file_path.write_text("x", encoding="utf-8")
    with pytest.raises(ValueError):
        resolve_browse_dir(str(file_path))


def test_browse_dirs_reports_no_child_dirs(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    payload = browse_dirs(str(empty))
    assert payload["items"] == []
    assert payload["truncated"] is False
    assert any(item["path"] for item in browse_roots())
