# H1 第一波（模块 A）：provider 无关异常目录 + 标准异常对象 + 重试/退避/令牌桶 + 连接/读取分离超时

时间：2026-11-30　分支：`main`　基线提交：`e26129a`（工作树另有兄弟波次在途改动，见 §7）

## 1. 范围与边界

本波只建立模块与 factory 注入，**未接线**到运行时：

- 未改 `runtime/session_worker.py`、`adapters/pydantic_ai.py`、`ui/`；
- 未改 `storage/`（本波不建表）、未改 `utils/redact.py`；
- 未新增第三方依赖（`httpx2` 2.16.2 随 `pydantic-ai-slim[openai,anthropic]` 已在 venv 内）；
- 未 `git add` / `commit` / `push`。

## 2. 文件清单

### 本波新增

| 文件 | 职责 |
|---|---|
| `src/agent_workbench/providers/errors.py` | 22 类异常目录 `CATALOG`、标准异常对象 `AgentError`、分类器 `classify`、request-id / provider-code 提取、取消判定 |
| `src/agent_workbench/providers/retry.py` | `RetryPolicy`、指数退避 + 抖动、`TokenBucket`（事件循环时钟）、进程级 `ProviderLimiters`、副作用闸门 `should_retry`、`run_with_retry` + `RetryExhausted` |
| `tests/test_provider_errors.py` | 真实构造 httpx 与 httpx2 异常、sqlite3/PermissionError/OSError/RuntimeError 逐条断言；本地真实 HTTP 429（httpx）与 500（httpx2.AsyncClient）服务；request-id 优先级；脱敏与往返 |
| `tests/test_provider_retry.py` | 策略参数与非法回退、退避区间与 Retry-After/上限、令牌桶真实计时与跨会话共享、本地服务 500→500→200 三次成功、uncertain 副作用拒绝重试、永久错误不重试 |

### 本波修改

| 文件 | 改动 |
|---|---|
| `src/agent_workbench/providers/factory.py` | 新增 `build_http_client(config)`（connect/read/write/pool 分离超时，params 可覆盖）；`build_model` 把该 client 注入 OpenAI / Anthropic Provider；`model_settings()` 行为保持不变 |
| `tests/test_provider_factory.py` | 新增默认超时与 params 覆盖两条断言（读 `client.timeout` 属性） |

## 3. `classify` 映射表

判定依据：**异常类型 + HTTP 状态码 + body/头部 code**；不靠 message 子串猜主分类（message 仅用于保留原文与提取 provider_code）。

| 输入（异常 / 状态 / body） | category | code | 默认可重试 | 恢复动作 |
|---|---|---|---|---|
| `httpx.ConnectError` | Connection | `connect_error` | 是 | retry → inspect_logs |
| `httpx.ConnectTimeout` / `ReadTimeout` / `WriteTimeout` / `PoolTimeout` | Timeout | `http_timeout` | 是 | retry → manual_recovery |
| `asyncio.TimeoutError` / SDK `*TimeoutError` | Timeout | `timeout` | 是 | retry → manual_recovery |
| `httpx.RemoteProtocolError`（非半包） | RemoteProtocol | `remote_protocol` | 是 | retry → continue_stream → inspect_logs |
| `httpx.RemoteProtocolError`（`incomplete chunked read` / `without sending complete message body`） | IncompleteStream | `incomplete_chunked` | 是 | continue_stream → retry → manual_recovery |
| HTTP 401 | Authentication | `http_401` | 否 | reauthenticate → open_settings → inspect_logs |
| HTTP 403 | Authorization | `http_403` | 否 | open_settings → contact_admin → inspect_logs |
| HTTP 404 | ModelNotFound | `http_404` | 否 | open_settings → switch_model → inspect_logs |
| HTTP 429，body 含 quota/insufficient_quota/billing/欠费/额度 | Quota | `http_429_quota` | 否 | contact_admin → open_settings → manual_recovery |
| HTTP 429，body 含 burst 或 `rate_limit_exceeded` 且带 Retry-After | BurstProtection | `http_429_burst` | 是 | retry_after → manual_recovery |
| HTTP 429，其余 | RateLimit | `http_429` | 是 | retry_after → retry → inspect_logs |
| HTTP 400，body 含 context_length/maximum context/token limit/length | ContextLength | `http_400_context` | 否 | compress_context → switch_model → manual_recovery |
| HTTP 400，body 含 content_filter/safety/moderation | ContentFilter | `http_400_content_filter` | 否 | manual_recovery → switch_model |
| HTTP 400，未命中上述两类 | Adapter | `http_400` | 否 | inspect_logs → manual_recovery |
| HTTP 5xx | ServerError | `http_5xx`（如 `http_500`） | 是 | retry_after → retry → contact_admin |
| SDK duck-type：`AuthenticationError`/`Unauthorized` | Authentication | `sdk_authentication` | 否 | 同 401 |
| SDK：`PermissionDenied`/`Forbidden` | Authorization | `sdk_authorization` | 否 | 同 403 |
| SDK：`RateLimitError`（细分同上） | Quota / BurstProtection / RateLimit | `sdk_quota` / `sdk_burst` / `sdk_rate_limit` | 按细分 | 同 429 |
| SDK：`NotFoundError` | ModelNotFound | `sdk_model_not_found` | 否 | 同 404 |
| SDK：`ContextWindow*` / body 上下文特征 | ContextLength | `sdk_context_length` | 否 | 同 400-context |
| SDK：`ContentFilter*` / `SafetyModeration*` | ContentFilter | `sdk_content_filter` | 否 | 同 400-filter |
| SDK：`InternalServerError` / `APIStatusError` / `APIError`（5xx） | ServerError | `sdk_server_error` / `sdk_api_error` | 是 | 同 5xx |
| SDK：`APIConnectionError` / `ConnectionError` | Connection | `sdk_connection` | 是 | 同 ConnectError |
| `sqlite3.Error` | Database | `database_error` | 否 | contact_admin → inspect_logs → manual_recovery |
| `PermissionError` | Permission | `permission_denied` | 否 | open_settings → manual_recovery |
| `OSError`（文件类） | Workspace | `os_error` | 否 | manual_recovery → inspect_logs |
| 自有适配器 `RuntimeError`（“模型运行结束但没有返回最终结果”等受控文案） | Adapter | `adapter_internal` | 否 | inspect_logs → manual_recovery |
| `asyncio.CancelledError` | Unknown（`code=cancelled`） | `cancelled` | 否 | 调用方须用 `is_cancellation()` 识别并保持向上抛出，不吞、不重试 |
| 其余未识别 | Unknown | `unknown` | 否 | inspect_logs → manual_recovery |

### httpx2 同构映射（运行时真实抛出的类型）

已在 venv 实测：`httpx2 2.16.2` 的异常类**不继承** `httpx` 同名类（独立层级），因此分类器对两个库分别按类名匹配；`import httpx2` 带 `try/except ImportError` 保护，未安装时不注册、不报错。`httpx2.Headers` 与 `httpx.Headers` 同接口（`.get` 大小写不敏感），`extract_request_id` 无需改动即可复用。

| httpx2 异常 | category | code | 默认可重试 | 说明 |
|---|---|---|---|---|
| `ConnectError` | Connection | `connect_error` | 是 | 与 httpx.ConnectError 同表 |
| `ConnectTimeout` / `ReadTimeout` / `WriteTimeout` / `PoolTimeout` / `TimeoutException` | Timeout | `http_timeout` | 是 | 含 `TimeoutException` 基类兜底 |
| `RemoteProtocolError`（半包文案） | IncompleteStream | `incomplete_chunked` | 是 | 同 httpx 判定 |
| `RemoteProtocolError`（其余） | RemoteProtocol | `remote_protocol` | 是 | 同 httpx 判定 |
| `SSEError` | IncompleteStream | `sse_incomplete` | 是 | SSE/事件流提前结束，按“不完整流”处理 |
| `ReadError` / `WriteError` / `DecodingError` / `ProtocolError` / `LocalProtocolError` / `CloseError` / `ProxyError` / `NetworkError` / `StreamError` | RemoteProtocol | `transport_error` | 是 | 传输层/解码/流中断；`StreamError` 虽继承 `RuntimeError`，在适配器内部错误判定之前先命中 |
| `HTTPStatusError` | 走状态码分支 | 同上表 401/403/404/429/400/5xx | 按细分 | 从 `exc.response` 取 headers/body，`exc.response` 为 None 时回落 duck-type |

### 目录中预留、本波分类器暂不主动映射的类别

`ToolExecution`、`ProcessCrash`、`A2A`、`Subscription`：目录条目、中文说明与默认动作已就位，待下一波在 adapter / runtime / 协作层抛出对应异常后接入。

## 4. 标准异常对象 `AgentError`

字段：`category, code, http_status, provider_code, request_id, message_raw, exception_type, chain(list[str]), traceback_text, provider, model, session_id, turn_id, retryable, recovery_actions(list[dict]), title_zh, explanation_zh, causes_zh(list[str]), suggestions_zh(list[str])`。

- `chain`：沿 `__cause__` / `__context__` 逐层保留 `类型名: 原文`，不丢原始英文；
- `traceback_text`：`traceback.format_exc()` 原文；
- `to_dict()`：所有字符串字段过 `utils/redact.py::redact`，列表/字典过 `redact_obj`；`from_dict()` 可完整往返落库 / 传 UI；
- 分类与恢复动作分离：同一 category 可按 http_status / 可重试性给不同动作；动作注册表 `RECOVERY_ACTIONS` 含 `reauthenticate / retry / retry_after / compress_context / switch_model / continue_stream / open_settings / contact_admin / inspect_logs / manual_recovery`，每项带 `label_zh / label_en`，可选 `detail_zh`。

## 5. pydantic-ai 0.77 真实签名核实结论

已读 `.venv/Lib/site-packages/pydantic_ai/providers/{openai,anthropic}.py` 与 `pydantic_ai/_http.py`：

- `OpenAIProvider(*, base_url=None, api_key=None, http_client=None, openai_client=None)` 接受 legacy `httpx.AsyncClient`，但带 `PydanticAIDeprecationWarning`，v3 将移除；
- `AnthropicProvider(*, api_key=None, base_url=None, anthropic_client=None, http_client=None)` 的 `http_client` 类型为 `httpx2.AsyncClient`，**直接拒绝 legacy `httpx.AsyncClient`**（`TypeError: ... this SDK uses httpx2`）；
- 因此 `build_http_client` 经官方 `create_async_httpx2_client(timeout=httpx2.Timeout(connect=..., read=..., write=..., pool=...))` 构造 `httpx2.AsyncClient`，两个 Provider 都接受；
- 超时默认值：connect `10.0s`、read `config.timeout_s`、write `30.0s`、pool `10.0s`；可被 `config.params` 的 `connect_timeout_s / read_timeout_s / write_timeout_s / pool_timeout_s` 覆盖；非法/非正数回退默认；
- 未新增实体字段、未改 Migration；`ModelSettings.timeout` 仍作为整体兜底，不再承担 connect 分离语义；
- 异常层级实测（`issubclass` 逐条核对）：`httpx2` 的 `ConnectError/ConnectTimeout/ReadTimeout/WriteTimeout/PoolTimeout/RemoteProtocolError/ReadError/WriteError/DecodingError/ProtocolError/HTTPStatusError/TimeoutException/NetworkError/RequestError/HTTPError` 均**不继承** `httpx` 同名类；解码错误在 httpx2 中名为 `DecodingError`（无 `DecodeError`）；另存在 `SSEError`、`StreamError`、`LocalProtocolError`、`ProxyError`、`CloseError`。

## 6. 给下一波接线的接口签名

### `providers/errors.py`

```python
def classify(
    exc: BaseException,
    *,
    provider: str | None = None,
    model: str | None = None,
    session_id: str | None = None,
    turn_id: str | None = None,
    response: Any = None,          # httpx.Response 或带 .headers/.status_code/.json() 的 SDK 响应
) -> AgentError

def extract_request_id(response_or_headers: Any, body: dict[str, Any] | None = None) -> str | None
def extract_provider_code(body: dict[str, Any] | None) -> str | None
def is_cancellation(exc: BaseException) -> bool

@dataclass(slots=True)
class AgentError:
    # 构造字段见 §4；落库/传 UI 用：
    def to_dict(self) -> dict[str, Any]
    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AgentError"
```

### `providers/retry.py`

```python
@dataclass(slots=True)
class SideEffectState:
    has_uncertain: bool = False
    has_non_idempotent_write: bool = False

@dataclass(slots=True)
class RetryPolicy:
    attempts: int = 3
    base_delay_s: float = 0.5
    max_delay_s: float = 8.0
    jitter_ratio: float = 0.2
    respect_retry_after: bool = True
    cap_total_s: float = 60.0
    @classmethod
    def from_params(cls, params: dict[str, Any] | None) -> "RetryPolicy"

def backoff_delay(
    attempt: int,
    policy: RetryPolicy,
    *,
    retry_after: float | None = None,
    rand: random.Random | None = None,
) -> float

class TokenBucket:
    def __init__(self, rate_per_s: float, burst: float)
    async def acquire(self, tokens: float = 1.0, *, timeout: float | None = None) -> bool
    def try_acquire(self, tokens: float = 1.0) -> bool
    def available(self) -> float

class ProviderLimiters:
    @classmethod
    def instance(cls) -> "ProviderLimiters"
    def for_key(self, provider: str, base_url: str | None, params: dict[str, Any] | None) -> TokenBucket
    def reset_for_tests(self) -> None

def should_retry(error: AgentError, *, side_effects: Any = None) -> bool

class RetryExhausted(Exception):
    last_error: AgentError

async def run_with_retry(
    operation: Callable[[], Awaitable[Any]],
    *,
    policy: RetryPolicy,
    limiter: TokenBucket,
    classifier: Callable[[BaseException], AgentError] | None = None,
    on_retry: Callable[[AgentError, int, float], None] | None = None,
    side_effects: Any = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> Any
```

接线要点（供 session_worker / adapter 下一波使用）：

1. `SideEffectState` 由当前 turn 的副作用记录构造：存在 `uncertain` 效果或非幂等写入时置真；`should_retry` 见到即拒绝自动重试，只走人工恢复；
2. `run_with_retry` 每次尝试前 `await limiter.acquire()`；`classifier` 默认 `classify`，可注入带 provider/model/session/turn 上下文的闭包；
3. `RetryExhausted.last_error` 即结构化 `AgentError`，供事件/笔记/UI 卡片直接消费；
4. `is_cancellation(exc)` 为真时必须向上抛，不进入重试与耗尽包装；
5. 限流桶按 `provider + base_url` 进程级共享；`params` 支持 `rate_limit_per_s`（默认 2.0）、`burst`（默认 4）。

## 7. 测试结果与边界

- 全量 `pytest -q`：**281 passed, 1 skipped, 0 failed**（原始输出见 `artifacts/harness/h1/pytest-A.txt`，约 188s）；
- 本波新增/修改测试 46 个测试函数、51 条用例（参数化展开后）全部通过；真实对象优先：httpx 与 httpx2 真实构造异常、本地 `http.server` 真实请求（httpx.Client 429、httpx2.AsyncClient 500）、真实 SQLite 异常、真实事件循环计时；未用 Mock 充当端到端验收；
- httpx2 覆盖结论：运行时经 `create_async_httpx2_client` 构造的 `httpx2.AsyncClient` 抛出的全部相关异常类型均已在 `classify` 命中（连接/超时/协议/半包/SSE/传输解码/HTTP 状态），并由一条 `httpx2.AsyncClient` 打本机 500 的真实请求用例端到端验证；
- 工作树中 `application/service.py`、`runtime/budget.py`、`runtime/guard.py`、`storage/migrations.py`、`tests/test_harness_budget.py`、`tests/test_harness_guard.py`、`tests/test_memory_policy.py` 为兄弟波次（H1 Budget/Guard）在途改动，**不属于本波**，本波未编辑；
- 未做：异常对象落库表（下一波 storage 迁移）、adapter/runtime 接线、UI 中文卡片、Cookie/password/URL 内嵌凭据脱敏扩展（归 UI 那波统一做，`to_dict` 已调用现有 `redact`）；
- 诚实边界：分类器不 import openai/anthropic SDK，仅 duck-type 取 `status_code/response/body`；未知形态一律落 `Unknown` 并保留原始类型与消息，不臆造 request-id 与 provider-code。
