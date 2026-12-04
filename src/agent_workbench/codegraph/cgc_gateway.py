"""CGC HTTP Gateway 适配器：唯一上游协议映射（规格 §5.1/§5.3）。

真实契约（G0 实测，docs/canvas/cgc-compatibility.md）：
- POST /api/v1/tools/call  {"name": ..., "arguments": {...}}
- POST /api/v1/query       {"query": "<cypher>", "params": {}}
- POST /api/v1/index      {"path": "<abs>", "repo_name": null, "branch": "main", "force": false}
- GET  /health、/api/v1/status、/api/v1/tools、/openapi.json

G0 阻塞（B1/B2）：gateway 后台索引不推进、索引不产生代码事实。
因此本适配器的 project() 只返回上游真实存在的事实（当前为 Repository 级），
绝不合成 File/Class/Function 节点。
"""

from __future__ import annotations

import asyncio
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from agent_workbench.codegraph.contracts import (
    GraphSnapshot,
    IndexGenerationSpec,
    ProviderInfo,
    ProviderJobStatus,
    ProviderTimeout,
    ProviderUnavailable,
    SearchResult,
)

DEFAULT_TIMEOUT_S = 15.0
STARTUP_TIMEOUT_S = 30.0


class CgcGateway:
    """AW 与 CGC 之间的唯一协议边界；loopback + 最小 allowlist。"""

    def __init__(
        self,
        base_url: str,
        *,
        timeout_s: float = DEFAULT_TIMEOUT_S,
        python_exe: str | None = None,
    ):
        if not base_url.startswith(("http://127.0.0.1:", "http://localhost:")):
            raise ValueError("CGC gateway 只允许 loopback")
        self.base_url = base_url.rstrip("/")
        self.timeout_s = timeout_s
        self.python_exe = python_exe
        self._loop: asyncio.AbstractEventLoop | None = None

    # -- transport ---------------------------------------------------------

    def _opener(self) -> urllib.request.OpenerDirector:
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _request(self, path: str, payload: dict[str, Any] | None = None,
                 method: str = "GET") -> dict[str, Any]:
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(
            self.base_url + path, data=data, method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with self._opener().open(req, timeout=self.timeout_s) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            raise ProviderUnavailable(f"CGC HTTP {exc.code}") from exc
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise ProviderTimeout(f"CGC timeout: {exc}") from exc

    @staticmethod
    def _data(payload: dict[str, Any]) -> dict[str, Any]:
        data = payload.get("data")
        return data if isinstance(data, dict) else {}

    # -- health ------------------------------------------------------------

    def health(self) -> dict[str, Any]:
        return self._request("/health")

    def status(self) -> dict[str, Any]:
        return self._request("/api/v1/status")

    def tools(self) -> list[dict[str, Any]]:
        payload = self._request("/api/v1/tools")
        return list(self._data(payload).get("tools") or [])

    def openapi(self) -> dict[str, Any]:
        return self._request("/openapi.json")

    # -- index / query ----------------------------------------------------

    def submit_index(self, path: str, *, force: bool = False) -> str:
        payload = self._request(
            "/api/v1/index",
            {"path": str(path), "repo_name": None, "branch": "main", "force": bool(force)},
        )
        job_id = str(self._data(payload).get("job_id") or "")
        if not job_id:
            raise ProviderUnavailable(f"CGC index 未返回 job_id: {payload}")
        return job_id

    def poll_index(self, job_id: str) -> ProviderJobStatus:
        payload = self._request("/api/v1/tools/call", {
            "name": "check_job_status", "arguments": {"job_id": job_id},
        })
        state = self._data(payload)
        status = str(state.get("status") or "")
        return ProviderJobStatus(
            provider_job_id=job_id,
            state=status or "pending",
            progress={"processed_files": state.get("processed_files"),
                     "total_files": state.get("total_files")},
            error=None,
        )

    def query(self, cypher: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        payload = self._request("/api/v1/query", {
            "query": cypher, "params": params or {},
        })
        data = self._data(payload)
        if payload.get("status") == "error" or data.get("success") is False:
            raise ProviderUnavailable(str(data.get("error") or "CGC query failed"))
        rows = data.get("results") or []
        return list(rows) if isinstance(rows, list) else []

    def find_code(self, query: str, repo_path: str | None = None) -> dict[str, Any]:
        arguments: dict[str, Any] = {"query": query}
        if repo_path:
            arguments["repo_path"] = repo_path
        payload = self._request("/api/v1/tools/call", {
            "name": "find_code", "arguments": arguments,
        })
        return self._data(payload)

    # -- provider Protocol -------------------------------------------------

    async def start(self, spec: IndexGenerationSpec) -> ProviderInfo:
        # G0：B1 阻塞——gateway 后台索引不推进。真实提交仍走 HTTP（契约冻结），
        # 但 AW 侧状态机把"受理"与"就绪"分开，成功判定必须经过 validating 查询。
        job_id = await asyncio.to_thread(self.submit_index, str(spec.snapshot_root))
        return ProviderInfo(provider_job_id=job_id, database_path=spec.database_path)

    async def submit_index(self, spec: IndexGenerationSpec) -> str:
        return await asyncio.to_thread(self.submit_index, str(spec.snapshot_root))

    async def poll_index(self, provider_job_id: str) -> ProviderJobStatus:
        return await asyncio.to_thread(self.poll_index, provider_job_id)

    async def search(self, query: str, limit: int) -> SearchResult:
        payload = await asyncio.to_thread(self.find_code, query)
        results = payload.get("results") or {}
        nodes: list[dict[str, Any]] = []
        for key in ("functions_by_name", "classes_by_name", "variables_by_name"):
            for item in (results.get(key) or []):
                if len(nodes) >= limit:
                    break
                nodes.append(dict(item))
        return SearchResult(query=query, nodes=nodes, truncated=len(nodes) >= limit)

    async def project(self, request: dict[str, Any]) -> GraphSnapshot:
        """固定只读查询模板（G0 实测 schema）；不做模型输入 Cypher。"""
        from agent_workbench.codegraph.queries import project_structure

        rows = await asyncio.to_thread(
            self.query, project_structure["cypher"], project_structure["params"]
        )
        nodes = [dict(row) for row in rows]
        return GraphSnapshot(
            generation_id=request.get("generation_id"),
            nodes=nodes, edges=[], truncated=False,
            warnings=["CGC 0.6.13 当前只返回 Repository 级事实（G0 B2）；"
                      "File/Class/Function 事实待上游修复"],
        )

    async def close(self) -> None:
        return None