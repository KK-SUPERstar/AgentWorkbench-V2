"""Provider-agnostic error catalog and structured exception object.

This module only classifies and describes failures; it does not retry, touch
the runtime, the adapter layer or the UI. Classification is based on exception
type, HTTP status and body/headers codes — never on substring guessing against
human-readable messages (messages are kept verbatim for diagnosis only).
"""

from __future__ import annotations

import sqlite3
import traceback
from dataclasses import dataclass, field
from typing import Any, Iterable

from agent_workbench.utils.redact import redact, redact_obj

# Both HTTPX flavors are optional at import time. pydantic-ai 0.77's Anthropic
# provider speaks httpx2; OpenAI-compatible code paths may still surface legacy
# httpx. The two exception hierarchies are independent (httpx2 classes do NOT
# subclass httpx classes), so each is matched separately.
try:  # pragma: no cover - import guard
    import httpx as _httpx
except ImportError:  # pragma: no cover
    _httpx = None

try:  # pragma: no cover - import guard
    import httpx2 as _httpx2
except ImportError:  # pragma: no cover
    _httpx2 = None


_HTTP_LIBS = tuple(lib for lib in (_httpx, _httpx2) if lib is not None)


def _is_http_exc(exc: BaseException, attr: str) -> bool:
    """True when ``exc`` matches the named class in either httpx or httpx2."""
    for lib in _HTTP_LIBS:
        cls = getattr(lib, attr, None)
        if cls is not None and isinstance(exc, cls):
            return True
    return False


# ---------------------------------------------------------------------------
# Recovery action registry (action kind -> bilingual labels)
# ---------------------------------------------------------------------------

RECOVERY_ACTIONS: dict[str, dict[str, str]] = {
    "reauthenticate": {
        "action": "reauthenticate",
        "label_zh": "重新登录或更新 API Key",
        "label_en": "Re-authenticate / refresh API key",
    },
    "retry": {
        "action": "retry",
        "label_zh": "重试请求",
        "label_en": "Retry request",
    },
    "retry_after": {
        "action": "retry_after",
        "label_zh": "等待后重试",
        "label_en": "Retry after backoff",
    },
    "compress_context": {
        "action": "compress_context",
        "label_zh": "压缩上下文后重试",
        "label_en": "Compress context and retry",
    },
    "switch_model": {
        "action": "switch_model",
        "label_zh": "切换模型",
        "label_en": "Switch model",
    },
    "continue_stream": {
        "action": "continue_stream",
        "label_zh": "安全发起新请求（标记中断）",
        "label_en": "Start a fresh request marked interrupted",
    },
    "open_settings": {
        "action": "open_settings",
        "label_zh": "检查模型与凭据设置",
        "label_en": "Open model / credential settings",
    },
    "contact_admin": {
        "action": "contact_admin",
        "label_zh": "联系管理员或供应商",
        "label_en": "Contact admin / provider",
    },
    "inspect_logs": {
        "action": "inspect_logs",
        "label_zh": "查看日志排查",
        "label_en": "Inspect logs",
    },
    "manual_recovery": {
        "action": "manual_recovery",
        "label_zh": "人工核验后手动恢复",
        "label_en": "Manual recovery after verification",
    },
}


def _action(kind: str, detail_zh: str | None = None) -> dict[str, str]:
    entry = dict(RECOVERY_ACTIONS[kind])
    if detail_zh:
        entry["detail_zh"] = detail_zh
    return entry


# ---------------------------------------------------------------------------
# Error catalog
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    category: str
    title_zh: str
    explanation_zh: str
    causes_zh: list[str]
    suggestions_zh: list[str]
    default_retryable: bool
    default_recovery_actions: list[dict[str, str]]


def _actions(*kinds: str, details: dict[str, str] | None = None) -> list[dict[str, str]]:
    details = details or {}
    return [_action(kind, details.get(kind)) for kind in kinds]


CATALOG: dict[str, CatalogEntry] = {
    "Authentication": CatalogEntry(
        category="Authentication",
        title_zh="认证失败",
        explanation_zh="供应商拒绝了当前凭据：API Key 缺失、无效、过期或未通过鉴权。",
        causes_zh=[
            "API Key 已过期或被吊销",
            "Key 复制不全、带了多余空格或字符",
            "请求未携带正确的鉴权头",
            "凭据对应的账号未开通该模型权限",
        ],
        suggestions_zh=[
            "在模型设置中重新填写或更新 API Key",
            "确认 Key 归属当前供应商与 base_url",
            "若使用多账号，检查默认凭据是否正确",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("reauthenticate", "open_settings", "inspect_logs"),
    ),
    "Authorization": CatalogEntry(
        category="Authorization",
        title_zh="无访问权限",
        explanation_zh="凭据有效，但当前账号没有访问该模型、功能或资源的权限（403）。",
        causes_zh=[
            "账号套餐不包含该模型",
            "缺少对应功能的开通权限",
            "组织/项目级策略禁止访问",
        ],
        suggestions_zh=[
            "联系管理员开通权限或升级套餐",
            "确认所选模型在当前账号可用范围内",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("open_settings", "contact_admin", "inspect_logs"),
    ),
    "RateLimit": CatalogEntry(
        category="RateLimit",
        title_zh="请求频率受限",
        explanation_zh="触发供应商通用速率限制（429），短时间内请求过多。",
        causes_zh=[
            "并发或连续请求超过每分钟配额",
            "共享 Key 被其他客户端同时使用",
            "供应商侧临时下调了限流阈值",
        ],
        suggestions_zh=[
            "退避等待后重试",
            "降低并发数，避免连续密集请求",
            "持续出现时联系供应商确认限流阈值",
        ],
        default_retryable=True,
        default_recovery_actions=_actions("retry_after", "retry", "inspect_logs"),
    ),
    "BurstProtection": CatalogEntry(
        category="BurstProtection",
        title_zh="突发流量保护",
        explanation_zh="供应商对瞬时突发请求做了保护，要求按 Retry-After 指示等待。",
        causes_zh=[
            "短时间集中发起多个请求",
            "重试风暴导致突发流量叠加",
        ],
        suggestions_zh=[
            "严格按响应的 Retry-After 时间等待",
            "降低重试并发，避免再次触发保护",
        ],
        default_retryable=True,
        default_recovery_actions=_actions("retry_after", "manual_recovery"),
    ),
    "Quota": CatalogEntry(
        category="Quota",
        title_zh="额度或计费不足",
        explanation_zh="账号配额用尽、欠费或计费信息无效，请求被供应商拒绝。",
        causes_zh=[
            "免费额度或套餐用量已耗尽",
            "账户欠费、余额不足",
            "支付/计费方式未配置或已失效",
        ],
        suggestions_zh=[
            "在供应商控制台充值或续费",
            "核对计费方式与账单状态",
            "额度恢复前避免重复自动重试",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("contact_admin", "open_settings", "manual_recovery"),
    ),
    "ModelNotFound": CatalogEntry(
        category="ModelNotFound",
        title_zh="模型不存在",
        explanation_zh="供应商返回 404：模型名称、接入点 ID 或部署地址无法识别。",
        causes_zh=[
            "model_id 填写错误或已下线",
            "接入点 ID（如 ep-...）与供应商项目不匹配",
            "base_url 指向的服务不含该模型",
        ],
        suggestions_zh=[
            "核对模型名称/接入点 ID 与供应商文档",
            "在模型设置中更换可用模型",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("open_settings", "switch_model", "inspect_logs"),
    ),
    "Connection": CatalogEntry(
        category="Connection",
        title_zh="连接失败",
        explanation_zh="无法与供应商建立网络连接：DNS、TCP、代理或对端不可达。",
        causes_zh=[
            "本机网络中断或 DNS 解析失败",
            "代理/VPN 配置错误或不可用",
            "供应商服务地址不可达或临时宕机",
            "防火墙拦截了出站连接",
        ],
        suggestions_zh=[
            "检查网络与代理设置后重试",
            "确认 base_url 正确且未被防火墙拦截",
            "仍失败时查看日志并联系网络管理员",
        ],
        default_retryable=True,
        default_recovery_actions=_actions("retry", "inspect_logs"),
    ),
    "RemoteProtocol": CatalogEntry(
        category="RemoteProtocol",
        title_zh="协议异常",
        explanation_zh="对端在通信过程中断开或返回了不符合协议的响应。",
        causes_zh=[
            "连接被对端或中间代理中途关闭",
            "响应报文不完整或格式异常",
            "网关/代理与客户端协议版本不匹配",
        ],
        suggestions_zh=[
            "退避后重试",
            "若是流式输出中断，可安全发起新请求并标记为中断",
            "重复出现时检查代理与网络链路",
        ],
        default_retryable=True,
        default_recovery_actions=_actions("retry", "continue_stream", "inspect_logs"),
    ),
    "Timeout": CatalogEntry(
        category="Timeout",
        title_zh="请求超时",
        explanation_zh="在规定时间内未完成连接、读取、写入或连接池获取。",
        causes_zh=[
            "供应商响应缓慢或排队过长",
            "请求上下文过长，处理时间超出超时设置",
            "网络链路拥塞导致传输延迟",
        ],
        suggestions_zh=[
            "稍后重试",
            "缩短上下文或减少一次性请求内容",
            "必要时在模型参数中调整超时时间",
        ],
        default_retryable=True,
        default_recovery_actions=_actions("retry", "manual_recovery"),
    ),
    "IncompleteStream": CatalogEntry(
        category="IncompleteStream",
        title_zh="流式响应不完整",
        explanation_zh="流式传输在中途断开，chunked 报文未接收完整，已生成内容不能当作完整结果。",
        causes_zh=[
            "对端在流输出期间断开连接",
            "网络抖动导致传输中断",
            "网关截断了长连接响应",
        ],
        suggestions_zh=[
            "对已收到的片段进行人工核验",
            "安全发起新请求并将本回合标记为中断",
            "避免把不完整内容误当作最终结果继续使用",
        ],
        default_retryable=True,
        default_recovery_actions=_actions("continue_stream", "retry", "manual_recovery"),
    ),
    "ServerError": CatalogEntry(
        category="ServerError",
        title_zh="服务端错误",
        explanation_zh="供应商返回 5xx，服务端内部出错或暂时不可用。",
        causes_zh=[
            "供应商服务临时故障或过载",
            "网关/上游服务内部错误",
            "供应商侧正在发布或维护",
        ],
        suggestions_zh=[
            "退避等待后重试",
            "持续失败时联系供应商确认服务状态",
        ],
        default_retryable=True,
        default_recovery_actions=_actions("retry_after", "retry", "contact_admin"),
    ),
    "ContextLength": CatalogEntry(
        category="ContextLength",
        title_zh="超出上下文长度",
        explanation_zh="请求的总 token 数超过模型上下文窗口限制（400 类请求错误）。",
        causes_zh=[
            "历史对话过长，累积 token 超限",
            "单次粘贴的内容或文件过大",
            "上下文限制配置与实际模型不符",
        ],
        suggestions_zh=[
            "压缩或裁剪历史上下文后重试",
            "拆分任务、分多次提交内容",
            "更换上下文窗口更大的模型",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("compress_context", "switch_model", "manual_recovery"),
    ),
    "ContentFilter": CatalogEntry(
        category="ContentFilter",
        title_zh="内容安全拦截",
        explanation_zh="请求或生成内容被供应商内容安全策略过滤。",
        causes_zh=[
            "输入内容命中安全审查规则",
            "生成过程被安全策略中断",
        ],
        suggestions_zh=[
            "调整提问内容，避免命中拦截规则",
            "必要时更换模型或策略",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("manual_recovery", "switch_model"),
    ),
    "ToolExecution": CatalogEntry(
        category="ToolExecution",
        title_zh="工具执行失败",
        explanation_zh="模型调用的本地工具在执行过程中出错。",
        causes_zh=[
            "工具参数与当前环境不匹配",
            "命令/文件操作被权限或路径守卫拒绝",
            "工具内部异常未被完全捕获",
        ],
        suggestions_zh=[
            "查看工具错误详情与日志",
            "人工核验后手动重试相关操作",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("manual_recovery", "inspect_logs"),
    ),
    "Adapter": CatalogEntry(
        category="Adapter",
        title_zh="适配器内部错误",
        explanation_zh="Agent 适配器在编排轮次、结果拼装或流式处理中出现内部错误。",
        causes_zh=[
            "模型运行结束但未返回最终结果",
            "事件流与状态机不一致",
            "适配器版本与模型返回格式不匹配",
        ],
        suggestions_zh=[
            "查看运行日志定位失败轮次",
            "人工核验后重新发起请求",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("inspect_logs", "manual_recovery"),
    ),
    "Workspace": CatalogEntry(
        category="Workspace",
        title_zh="工作区文件错误",
        explanation_zh="本地工作区文件或目录操作失败（读写、路径、目录不存在等）。",
        causes_zh=[
            "文件被占用或路径不存在",
            "工作区根目录配置有误",
            "磁盘或文件系统异常",
        ],
        suggestions_zh=[
            "检查工作区路径与文件占用状态",
            "人工核验文件后手动恢复",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("manual_recovery", "inspect_logs"),
    ),
    "Permission": CatalogEntry(
        category="Permission",
        title_zh="权限被拒绝",
        explanation_zh="操作系统或工作区策略拒绝了当前操作（权限错误）。",
        causes_zh=[
            "文件/目录访问权限不足",
            "会话工具策略未开放写或终端权限",
            "操作路径越出工作区边界",
        ],
        suggestions_zh=[
            "在会话/Agent 权限设置中开放对应权限",
            "确认操作未越出工作区边界",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("open_settings", "manual_recovery"),
    ),
    "ProcessCrash": CatalogEntry(
        category="ProcessCrash",
        title_zh="子进程崩溃",
        explanation_zh="被调用的外部子进程异常退出或崩溃。",
        causes_zh=[
            "命令本身错误或资源不足",
            "子进程被系统终止",
            "运行环境缺少依赖",
        ],
        suggestions_zh=[
            "查看子进程退出码与输出",
            "修正命令后重试",
        ],
        default_retryable=True,
        default_recovery_actions=_actions("retry", "inspect_logs"),
    ),
    "Database": CatalogEntry(
        category="Database",
        title_zh="数据库错误",
        explanation_zh="本地 SQLite 存储在读写、迁移或查询时出错。",
        causes_zh=[
            "数据库文件损坏或被占用",
            "迁移版本不一致",
            "磁盘空间不足",
        ],
        suggestions_zh=[
            "检查数据库文件与磁盘空间",
            "查看日志，必要时从备份恢复",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("contact_admin", "inspect_logs", "manual_recovery"),
    ),
    "A2A": CatalogEntry(
        category="A2A",
        title_zh="跨 Agent 通信错误",
        explanation_zh="Agent 间投递、订阅或唤醒环节出现错误。",
        causes_zh=[
            "对端会话不在线或已归档",
            "消息投递状态不一致",
            "订阅关系配置错误",
        ],
        suggestions_zh=[
            "检查协作双方会话状态",
            "查看消息投递日志",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("contact_admin", "inspect_logs"),
    ),
    "Subscription": CatalogEntry(
        category="Subscription",
        title_zh="订阅状态异常",
        explanation_zh="账号订阅、套餐或开通状态异常导致服务不可用。",
        causes_zh=[
            "订阅到期或未激活",
            "套餐不包含当前调用项",
        ],
        suggestions_zh=[
            "在供应商或设置中核对订阅状态",
            "联系管理员处理开通/续费",
        ],
        default_retryable=False,
        default_recovery_actions=_actions("open_settings", "contact_admin"),
    ),
    "Unknown": CatalogEntry(
        category="Unknown",
        title_zh="未知错误",
        explanation_zh="无法归入已知分类的异常；原始类型与消息已完整保留以供排查。",
        causes_zh=["未识别的异常类型", "供应商返回了未覆盖的错误形态"],
        suggestions_zh=["查看日志与原始堆栈", "人工核验后手动恢复"],
        default_retryable=False,
        default_recovery_actions=_actions("inspect_logs", "manual_recovery"),
    ),
}


# ---------------------------------------------------------------------------
# Structured error object
# ---------------------------------------------------------------------------


@dataclass(slots=True)
class AgentError:
    category: str
    code: str
    message_raw: str
    exception_type: str
    chain: list[str] = field(default_factory=list)
    traceback_text: str = ""
    http_status: int | None = None
    provider_code: str | None = None
    request_id: str | None = None
    provider: str | None = None
    model: str | None = None
    session_id: str | None = None
    turn_id: str | None = None
    retryable: bool = False
    recovery_actions: list[dict[str, Any]] = field(default_factory=list)
    title_zh: str = ""
    explanation_zh: str = ""
    causes_zh: list[str] = field(default_factory=list)
    suggestions_zh: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "code": self.code,
            "http_status": self.http_status,
            "provider_code": self.provider_code,
            "request_id": self.request_id,
            "message_raw": redact(self.message_raw),
            "exception_type": self.exception_type,
            "chain": [redact(item) for item in self.chain],
            "traceback_text": redact(self.traceback_text),
            "provider": self.provider,
            "model": self.model,
            "session_id": self.session_id,
            "turn_id": self.turn_id,
            "retryable": self.retryable,
            "recovery_actions": redact_obj(self.recovery_actions),
            "title_zh": self.title_zh,
            "explanation_zh": self.explanation_zh,
            "causes_zh": [redact(item) for item in self.causes_zh],
            "suggestions_zh": [redact(item) for item in self.suggestions_zh],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AgentError":
        data = data or {}
        return cls(
            category=str(data.get("category") or "Unknown"),
            code=str(data.get("code") or "unknown"),
            http_status=data.get("http_status"),
            provider_code=data.get("provider_code"),
            request_id=data.get("request_id"),
            message_raw=str(data.get("message_raw") or ""),
            exception_type=str(data.get("exception_type") or ""),
            chain=list(data.get("chain") or []),
            traceback_text=str(data.get("traceback_text") or ""),
            provider=data.get("provider"),
            model=data.get("model"),
            session_id=data.get("session_id"),
            turn_id=data.get("turn_id"),
            retryable=bool(data.get("retryable", False)),
            recovery_actions=list(data.get("recovery_actions") or []),
            title_zh=str(data.get("title_zh") or ""),
            explanation_zh=str(data.get("explanation_zh") or ""),
            causes_zh=list(data.get("causes_zh") or []),
            suggestions_zh=list(data.get("suggestions_zh") or []),
        )


# ---------------------------------------------------------------------------
# Helpers: chain, headers, body extraction
# ---------------------------------------------------------------------------


def build_catalog_error(
    category: str,
    *,
    code: str,
    message_raw: str,
    provider: str | None = None,
    model: str | None = None,
    session_id: str | None = None,
    turn_id: str | None = None,
    retryable: bool | None = None,
    explanation_zh: str | None = None,
    suggestions_zh: list[str] | None = None,
    recovery_actions: list[dict[str, Any]] | None = None,
) -> AgentError:
    """Build an AgentError straight from the catalog (H1 guard/runtime paths).

    Chinese labels always come from the catalog entry; callers only supply the
    machine category, code and raw message. Missing optional fields fall back
    to the catalog defaults instead of being hand-written in the runtime.
    """
    entry = CATALOG.get(category) or CATALOG["Unknown"]
    return AgentError(
        category=category,
        code=code,
        http_status=None,
        provider_code=None,
        request_id=None,
        message_raw=message_raw,
        exception_type=type(Exception).__name__,
        chain=[message_raw],
        traceback_text="",
        provider=provider,
        model=model,
        session_id=session_id,
        turn_id=turn_id,
        retryable=bool(entry.default_retryable if retryable is None else retryable),
        recovery_actions=list(recovery_actions or entry.default_recovery_actions),
        title_zh=entry.title_zh,
        explanation_zh=explanation_zh or entry.explanation_zh,
        causes_zh=list(entry.causes_zh),
        suggestions_zh=list(suggestions_zh or entry.suggestions_zh),
    )


def _exception_chain(exc: BaseException) -> list[str]:
    """Walk __cause__ / __context__ and keep every layer verbatim."""
    chain: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        chain.append(f"{type(current).__name__}: {current}")
        current = current.__cause__ or current.__context__
    return chain


def _headers_of(response: Any) -> Any:
    if response is None:
        return None
    headers = getattr(response, "headers", None)
    if headers is not None:
        return headers
    if hasattr(response, "get"):
        return response
    return None


_REQUEST_ID_HEADERS = (
    "x-request-id",
    "x-amzn-requestid",
    "cf-ray",
    "x-goog-request-id",
    "openai-request-id",
    "x-ms-request-id",
    "request-id",
)


def extract_request_id(response_or_headers: Any, body: dict[str, Any] | None = None) -> str | None:
    """Pull a request id from provider headers, falling back to the JSON body.

    Returns None when nothing matches; an id is never invented.
    """
    headers = _headers_of(response_or_headers)
    if headers is not None:
        for name in _REQUEST_ID_HEADERS:
            value = headers.get(name) if hasattr(headers, "get") else None
            if value:
                return str(value)
    if isinstance(body, dict):
        for key in ("request_id", "id"):
            value = body.get(key)
            if value:
                return str(value)
        error = body.get("error")
        if isinstance(error, dict) and error.get("request_id"):
            return str(error["request_id"])
    return None


def extract_provider_code(body: dict[str, Any] | None) -> str | None:
    """Provider-specific error code from the JSON body."""
    if not isinstance(body, dict):
        return None
    error = body.get("error")
    if isinstance(error, dict):
        for key in ("code", "type"):
            if error.get(key):
                return str(error[key])
    for key in ("code", "type"):
        if body.get(key):
            return str(body[key])
    return None


def _read_body(response: Any) -> dict[str, Any] | None:
    if response is None:
        return None
    body = getattr(response, "body", None)
    if isinstance(body, dict):
        return body
    json_fn = getattr(response, "json", None)
    if callable(json_fn):
        try:
            parsed = json_fn()
            if isinstance(parsed, dict):
                return parsed
        except Exception:  # noqa: BLE001 - non-JSON body is fine
            return None
    return None


def _status_of(response: Any) -> int | None:
    if response is None:
        return None
    status = getattr(response, "status_code", None)
    if status is None:
        status = getattr(response, "status", None)
    return int(status) if status is not None else None


def _body_text(body: dict[str, Any] | None) -> str:
    if not isinstance(body, dict):
        return ""
    parts: list[str] = []
    error = body.get("error")
    if isinstance(error, dict):
        parts.append(str(error.get("message") or ""))
        parts.append(str(error.get("type") or ""))
        parts.append(str(error.get("code") or ""))
    for key in ("message", "type", "code"):
        parts.append(str(body.get(key) or ""))
    return " ".join(parts).lower()


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


def is_cancellation(exc: BaseException) -> bool:
    """True for asyncio.CancelledError; callers must let it propagate upward."""
    return isinstance(exc, asyncio_cancelled_error())


def asyncio_cancelled_error() -> type[BaseException]:
    import asyncio

    return asyncio.CancelledError


def _is_adapter_internal(message: str) -> bool:
    """Our own adapter raises these controlled RuntimeErrors; not provider text."""
    markers = (
        "模型运行结束但没有返回最终结果",
        "adapter produced no final result",
        "adapter event stream ended without a final result",
    )
    return any(marker in message for marker in markers)


def _looks_quota(text: str) -> bool:
    return any(token in text for token in ("quota", "insufficient_quota", "billing", "balance", "欠费", "额度"))


def _looks_burst(text: str, has_retry_after: bool) -> bool:
    return "burst" in text or ("rate_limit_exceeded" in text and has_retry_after)


def _looks_context(text: str) -> bool:
    return any(token in text for token in ("context_length", "context length", "maximum context", "too many tokens", "token limit", "length"))


def _looks_content_filter(text: str) -> bool:
    return any(token in text for token in ("content_filter", "content filter", "safety", "moderation", "refusal"))


def _sdk_classname(exc: BaseException) -> str:
    return type(exc).__name__.lower()


# HTTP transport exception classes matched across both httpx and httpx2. The
# two hierarchies do not share base classes, so names are resolved per library.
_TIMEOUT_ATTRS = ("ConnectTimeout", "ReadTimeout", "WriteTimeout", "PoolTimeout", "TimeoutException")
_CONNECT_ATTRS = ("ConnectError",)
_SSE_ATTRS = ("SSEError",)
_REMOTE_ATTRS = (
    "ReadError", "WriteError", "DecodingError", "DecodeError",
    "ProtocolError", "LocalProtocolError", "CloseError", "ProxyError",
    "NetworkError", "StreamError",
)


def _find_response(exc: BaseException | None) -> Any:
    """Walk ``__cause__``/``__context__`` to a response-bearing exception.

    SDK wrappers (pydantic-ai / openai-python) often keep the original
    ``HTTPStatusError`` one level down; status, body, headers and request id
    must be read from that underlying response rather than the wrapper.
    """
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        response = getattr(cur, "response", None)
        if response is not None:
            return response
        cur = cur.__cause__ or cur.__context__
    return None


def classify(
    exc: BaseException,
    *,
    provider: str | None = None,
    model: str | None = None,
    session_id: str | None = None,
    turn_id: str | None = None,
    response: Any = None,
) -> AgentError:
    """Classify an exception by type, HTTP status and body code — not by message guessing.

    The original English message, type and chain are preserved verbatim; Chinese
    descriptions come from the catalog only.
    """
    # Locate a response attached to the exception (httpx/httpx2 HTTPStatusError
    # and SDK errors often expose `.response` / `.body` without us importing those SDKs).
    if response is None:
        response = _find_response(exc)
    body = _read_body(response)
    status = _status_of(response)
    provider_code = extract_provider_code(body)
    request_id = extract_request_id(response, body)
    body_text = _body_text(body)
    has_retry_after = False
    headers = _headers_of(response)
    if headers is not None and hasattr(headers, "get"):
        has_retry_after = headers.get("retry-after") is not None

    category = "Unknown"
    code = "unknown"
    retryable: bool | None = None

    # --- Exception type based mapping -------------------------------------
    if isinstance(exc, sqlite3.Error):
        category, code = "Database", "database_error"
    elif isinstance(exc, PermissionError):
        category, code = "Permission", "permission_denied"
    elif isinstance(exc, OSError):
        category, code = "Workspace", "os_error"
    elif isinstance(exc, asyncio_cancelled_error()):
        category, code = "Unknown", "cancelled"
    elif any(_is_http_exc(exc, attr) for attr in _TIMEOUT_ATTRS):
        category, code = "Timeout", "http_timeout"
    elif any(_is_http_exc(exc, attr) for attr in _CONNECT_ATTRS):
        category, code = "Connection", "connect_error"
    elif any(_is_http_exc(exc, attr) for attr in _SSE_ATTRS):
        # SSE/stream ended before the message was complete: treat as an incomplete stream.
        category, code = "IncompleteStream", "sse_incomplete"
    elif _is_http_exc(exc, "RemoteProtocolError"):
        raw_msg = str(exc).lower()
        if "incomplete chunked read" in raw_msg or "without sending complete message body" in raw_msg:
            category, code = "IncompleteStream", "incomplete_chunked"
        else:
            category, code = "RemoteProtocol", "remote_protocol"
    elif any(_is_http_exc(exc, attr) for attr in _REMOTE_ATTRS):
        category, code = "RemoteProtocol", "transport_error"
    elif _is_http_exc(exc, "HTTPStatusError") or status is not None:
        category, code, retryable = _classify_http(
            status, body_text, has_retry_after, provider_code
        )
    elif isinstance(exc, RuntimeError) and _is_adapter_internal(str(exc)):
        category, code = "Adapter", "adapter_internal"
    elif isinstance(exc, TimeoutError) or _sdk_classname(exc).endswith("timeouterror"):
        category, code = "Timeout", "timeout"
    else:
        # Duck-typed SDK exceptions: inspect class name and attributes only.
        category, code, retryable = _classify_sdk(exc, status, body_text)

    entry = CATALOG[category]
    if retryable is None:
        retryable = entry.default_retryable

    message_raw = f"{type(exc).__name__}: {exc}"
    chain = _exception_chain(exc)
    traceback_text = traceback.format_exc()

    return AgentError(
        category=category,
        code=code,
        http_status=status,
        provider_code=provider_code,
        request_id=request_id,
        message_raw=message_raw,
        exception_type=type(exc).__name__,
        chain=chain,
        traceback_text=traceback_text,
        provider=provider,
        model=model,
        session_id=session_id,
        turn_id=turn_id,
        retryable=bool(retryable),
        recovery_actions=[dict(a) for a in entry.default_recovery_actions],
        title_zh=entry.title_zh,
        explanation_zh=entry.explanation_zh,
        causes_zh=list(entry.causes_zh),
        suggestions_zh=list(entry.suggestions_zh),
    )


def _classify_http(
    status: int | None,
    body_text: str,
    has_retry_after: bool,
    provider_code: str | None,
) -> tuple[str, str, bool | None]:
    if status is None:
        return "Unknown", "unknown_http", None

    if status == 401:
        return "Authentication", "http_401", False
    if status == 403:
        return "Authorization", "http_403", False
    if status == 404:
        return "ModelNotFound", "http_404", False
    if status == 429:
        if _looks_quota(body_text):
            return "Quota", "http_429_quota", False
        if _looks_burst(body_text, has_retry_after):
            return "BurstProtection", "http_429_burst", True
        return "RateLimit", "http_429", True
    if status == 400:
        if _looks_context(body_text):
            return "ContextLength", "http_400_context", False
        if _looks_content_filter(body_text):
            return "ContentFilter", "http_400_content_filter", False
        return "Adapter", "http_400", False
    if 500 <= status < 600:
        return "ServerError", f"http_{status}", True
    return "Unknown", f"http_{status}", None


def _classify_sdk(
    exc: BaseException,
    status: int | None,
    body_text: str,
) -> tuple[str, str, bool | None]:
    name = _sdk_classname(exc)

    if any(token in name for token in ("authenticationerror", "unauthorized")):
        return "Authentication", "sdk_authentication", False
    if any(token in name for token in ("permissiondenied", "forbidden")):
        return "Authorization", "sdk_authorization", False
    if "ratelimiterror" in name:
        if _looks_quota(body_text):
            return "Quota", "sdk_quota", False
        if _looks_burst(body_text, False):
            return "BurstProtection", "sdk_burst", True
        return "RateLimit", "sdk_rate_limit", True
    if "notfounderror" in name:
        return "ModelNotFound", "sdk_model_not_found", False
    if any(token in name for token in ("contextwindow", "contextlength")):
        return "ContextLength", "sdk_context_length", False
    if any(token in name for token in ("contentfilter", "safetymoderation")):
        return "ContentFilter", "sdk_content_filter", False
    if any(token in name for token in ("internalservererror", "apierror", "apistatuserror")):
        if status is not None and 500 <= status < 600:
            return "ServerError", "sdk_server_error", True
        return "ServerError", "sdk_api_error", True
    if any(token in name for token in ("apiconnectionerror", "connectionerror")):
        return "Connection", "sdk_connection", True
    if "contextwindowexceeded" in name or _looks_context(body_text):
        return "ContextLength", "sdk_context_length", False
    return "Unknown", "sdk_unknown", None
