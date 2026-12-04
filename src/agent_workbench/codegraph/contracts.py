"""CodeGraphContext provider 抽象与契约（规格 §5.3）。

AW 自定义 Protocol，不是 CGC 官方 Python API。真实集成受 G0 阻塞
（见 docs/canvas/cgc-compatibility.md）：CGC 0.6.13 索引不产生代码事实节点，
因此真实 provider 的 project() 目前只能返回 Repository 级事实；AW 侧状态机、
CAS、授权与重放不依赖 CGC 是否可用。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True)
class IndexGenerationSpec:
    """AW 创建的索引代次规格；所有路径由 AW 解析，provider 禁止接收外部根路径。"""

    workspace_id: str
    generation_id: str
    snapshot_root: Path
    database_path: Path
    manifest_hash: str
    provider_version: str = "cgc-0.6.13"
    backend: str = "falkordb"


@dataclass(frozen=True)
class ProviderInfo:
    provider_job_id: str
    database_path: Path


@dataclass(frozen=True)
class ProviderJobStatus:
    provider_job_id: str
    state: str  # queued|indexing|validating|ready|failed|cancelled
    progress: dict[str, Any] = field(default_factory=dict)
    error: str | None = None


@dataclass(frozen=True)
class SearchResult:
    query: str
    nodes: list[dict[str, Any]]
    truncated: bool = False


@dataclass(frozen=True)
class GraphSnapshot:
    """AW 规范化的图谱事实（规格 §6.2 GraphSnapshot）。"""

    generation_id: str | None
    nodes: list[dict[str, Any]]
    edges: list[dict[str, Any]]
    truncated: bool = False
    next_cursor: str | None = None
    warnings: list[str] = field(default_factory=list)


class CodeGraphProvider(Protocol):
    """AW 侧唯一允许的图谱引擎接口（规格 §5.3）。"""

    async def start(self, spec: IndexGenerationSpec) -> ProviderInfo: ...

    async def submit_index(self, spec: IndexGenerationSpec) -> str: ...

    async def poll_index(self, provider_job_id: str) -> ProviderJobStatus: ...

    async def search(self, query: str, limit: int) -> SearchResult: ...

    async def project(self, request: dict[str, Any]) -> GraphSnapshot: ...

    async def close(self) -> None: ...


class ProviderUnavailable(RuntimeError):
    """CGC 未安装 / 不可用（503 CGC_UNAVAILABLE 的 provider 侧来源）。"""


class ProviderTimeout(RuntimeError):
    """provider 超时（504 CGC_TIMEOUT）。"""
