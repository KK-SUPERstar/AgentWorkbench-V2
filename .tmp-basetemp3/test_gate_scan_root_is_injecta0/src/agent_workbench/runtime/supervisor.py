from __future__ import annotations

import asyncio
import json
from collections import deque
from datetime import datetime, timezone
from typing import Any

from agent_workbench.domain.entities import utc_now
from agent_workbench.runtime.events import RuntimeEvent
from agent_workbench.utils.ids import new_id
from agent_workbench.utils.redact import redact

SUPERVISORS_KEY = "supervisors"
ALERTS_KEY = "supervisor_alerts"

_SUPERVISOR_PROMPT = """你是 AgentWorkbench 的监督 Agent，只做执行质量监督，不直接修改文件或运行命令。
你会收到其他 Agent 的本地执行记录摘要、告警和用户问题。请：
1. 先用记录中的任务 ID、Agent、工具、状态、错误和时间作为证据；
2. 区分“已确认事实”和“推测”；
3. 用简洁中文指出风险、可能原因、建议的下一步；
4. 不声称自己执行了未发生的操作；需要暂停/恢复时明确说明应由 Runtime 或用户执行。
默认只提醒，不自动干预。"""


class SupervisorService:
    """Minimal usable Supervisor Agent on top of the existing runtime.

    Supervision is a configuration + local event recorder + rule engine. It does
    not create a second runtime, scheduler, or process. The model is only called
    when the user asks a question in the supervisor session; rule alerts are
    local and never call the model automatically.
    """

    def __init__(self, service):
        self.service = service
        self.repo = service.repo
        self.event_bus = service.event_bus
        self._events: dict[str, deque[dict[str, Any]]] = {}
        self._failure_times: dict[str, deque[float]] = {}
        self._last_alert_key: dict[str, float] = {}
        self._watch_task: asyncio.Task | None = None
        self._closed = False
        self.event_bus.subscribe(self._on_event)

    # ---- config persistence --------------------------------------------
    def _load(self, key: str, default):
        raw = self.repo.settings.get(key, "")
        if not raw:
            return default
        try:
            value = json.loads(raw)
        except Exception:
            return default
        return value if isinstance(value, type(default)) else default

    def _save(self, key: str, value) -> None:
        self.repo.settings.set(key, json.dumps(value, ensure_ascii=False, default=str))

    def list_supervisors(self) -> list[dict[str, Any]]:
        return self._load(SUPERVISORS_KEY, [])

    def get_supervisor(self, supervisor_id: str) -> dict[str, Any] | None:
        return next((item for item in self.list_supervisors() if item.get("id") == supervisor_id), None)

    def create_supervisor(
        self, *, name: str, model_config_id: str, target_session_ids: list[str],
        mode: str = "remind", auto_pause: bool = False,
    ) -> dict[str, Any]:
        if not name.strip():
            raise ValueError("监督名称不能为空")
        model = self.repo.models.get(model_config_id)
        if model is None:
            raise KeyError("模型配置不存在")
        targets = [sid for sid in dict.fromkeys(target_session_ids) if self.repo.sessions.get(sid)]
        if not targets:
            raise ValueError("至少选择一个被监督的 Agent 会话")
        session = self.service.create_session(
            name=f"监督 · {name.strip()[:40]}",
            model_config_id=model_config_id,
            system_prompt=_SUPERVISOR_PROMPT,
            permissions={
                "read": False, "write": False, "terminal": False, "dangerous": False,
            },
            memory_enabled=False,
        )
        config = {
            "id": new_id("sup"),
            "name": name.strip()[:80],
            "model_config_id": model_config_id,
            "session_id": session.id,
            "target_session_ids": targets,
            "mode": "auto" if mode == "auto" else "remind",
            "auto_pause": bool(auto_pause),
            "enabled": True,
            "created_at": utc_now(),
        }
        configs = self.list_supervisors()
        configs.append(config)
        self._save(SUPERVISORS_KEY, configs)
        self.event_bus.emit("supervisor", session.id, action="created", supervisor=config)
        return config

    def update_supervisor(self, supervisor_id: str, **changes) -> dict[str, Any]:
        configs = self.list_supervisors()
        target = next((item for item in configs if item.get("id") == supervisor_id), None)
        if target is None:
            raise KeyError("监督配置不存在")
        for key in ("name", "mode", "enabled", "auto_pause", "target_session_ids"):
            if key in changes:
                target[key] = changes[key]
        if "model_config_id" in changes and changes["model_config_id"] != target.get("model_config_id"):
            model = self.repo.models.get(changes["model_config_id"])
            if model is None:
                raise KeyError("模型配置不存在")
            session = self.repo.sessions.get(target.get("session_id", ""))
            if session is not None:
                session.model_config_id = model.id
                session.model_snapshot = model.snapshot()
                self.service.update_session(session)
            target["model_config_id"] = model.id
        self._save(SUPERVISORS_KEY, configs)
        return target

    def delete_supervisor(self, supervisor_id: str) -> None:
        configs = [item for item in self.list_supervisors() if item.get("id") != supervisor_id]
        self._save(SUPERVISORS_KEY, configs)

    def is_supervisor_session(self, session_id: str) -> bool:
        return any(item.get("session_id") == session_id for item in self.list_supervisors())

    def supervisor_for_session(self, session_id: str) -> dict[str, Any] | None:
        return next(
            (item for item in self.list_supervisors() if item.get("session_id") == session_id),
            None,
        )

    # ---- local event record ---------------------------------------------
    def _targets(self) -> dict[str, list[dict[str, Any]]]:
        mapping: dict[str, list[dict[str, Any]]] = {}
        for config in self.list_supervisors():
            if not config.get("enabled", True):
                continue
            for sid in config.get("target_session_ids", []):
                mapping.setdefault(sid, []).append(config)
        return mapping

    def _on_event(self, event: RuntimeEvent) -> None:
        if self._closed or not event.session_id:
            return
        # A supervisor's own turn must never wake itself or another supervisor.
        if event.kind == "supervisor_alert" or self.is_supervisor_session(event.session_id):
            return
        configs = self._targets().get(event.session_id)
        if not configs:
            return
        record = {
            "kind": event.kind,
            "session_id": event.session_id,
            "timestamp": event.timestamp,
            "data": _safe_data(event.data),
        }
        bucket = self._events.setdefault(event.session_id, deque(maxlen=240))
        bucket.append(record)
        self._evaluate_rules(event, configs)

    def _evaluate_rules(self, event: RuntimeEvent, configs: list[dict[str, Any]]) -> None:
        now = datetime.now(timezone.utc).timestamp()
        data = event.data
        if event.kind == "tool_result":
            call = data.get("tool_call") or {}
            status = str(call.get("status") or "")
            if status in {"failed", "denied", "error"}:
                times = self._failure_times.setdefault(event.session_id, deque(maxlen=20))
                times.append(now)
                recent = [t for t in times if now - t <= 600]
                self._failure_times[event.session_id] = deque(recent, maxlen=20)
                tool = str(call.get("tool_name") or "工具")
                detail = str(call.get("error") or call.get("result_text") or "")[:240]
                if len(recent) >= 3:
                    self._alert(
                        configs, event.session_id, "repeated_failure", "warning",
                        f"最近 10 分钟内连续出现 {len(recent)} 次工具失败；最近一次：{tool}",
                        detail,
                    )
        elif event.kind == "turn_finished" and data.get("status") == "failed":
            self._alert(
                configs, event.session_id, "turn_failed", "warning",
                "Agent 轮次执行失败，任务可能没有进展。",
                str(data.get("error") or "")[:300],
            )
        elif event.kind == "task":
            status = str(data.get("status") or "")
            if status in {"budget_exceeded", "paused"} and data.get("reason"):
                self._alert(
                    configs, event.session_id, "task_blocked", "warning",
                    f"任务状态变为 {status}，需要关注。",
                    str(data.get("reason") or "")[:300],
                )
        elif event.kind == "delivery":
            status = str(data.get("status") or "")
            if status in {"uncertain", "failed"}:
                self._alert(
                    configs, event.session_id, f"delivery_{status}", "warning",
                    f"协作投递状态为 {status}，可能有外部副作用或通信中断。",
                    str(data.get("note") or "")[:300],
                )
        elif event.kind == "session_status":
            status = str(data.get("status") or "")
            if status == "failed":
                self._alert(
                    configs, event.session_id, "session_failed", "warning",
                    "Agent 会话进入失败状态。", "",
                )

    def _alert(
        self, configs: list[dict[str, Any]], target_session_id: str, kind: str,
        severity: str, message: str, detail: str = "",
    ) -> None:
        now = datetime.now(timezone.utc).timestamp()
        for config in configs:
            dedup_key = f"{config.get('id')}:{target_session_id}:{kind}"
            if now - self._last_alert_key.get(dedup_key, 0) < 120:
                continue
            self._last_alert_key[dedup_key] = now
            alert = {
                "id": new_id("alert"),
                "supervisor_id": config.get("id"),
                "target_session_id": target_session_id,
                "kind": kind,
                "severity": severity,
                "message": message,
                "detail": detail,
                "status": "open",
                "created_at": utc_now(),
            }
            alerts = self._load(ALERTS_KEY, [])
            alerts.append(alert)
            action = "reminded"
            if config.get("auto_pause"):
                task = next(
                    (t for t in self.repo.tasks.list(status="running", session_id=target_session_id, limit=5)),
                    None,
                )
                if task is not None:
                    try:
                        self.service.pause_task(task.id, f"监督自动暂停：{message}")
                        self.service.stop_session(target_session_id)
                        alert["status"] = "auto_paused"
                        alert["task_id"] = task.id
                        action = "auto_paused"
                    except Exception as exc:  # noqa: BLE001
                        alert["detail"] = (detail + f"；自动暂停失败：{exc}")[:500]
            self._save(ALERTS_KEY, alerts[-300:])
            self.event_bus.emit(
                "supervisor_alert", config.get("session_id"),
                alert=alert, target_session_id=target_session_id, action=action,
            )

    def alerts(self, *, supervisor_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        values = self._load(ALERTS_KEY, [])
        if supervisor_id:
            values = [item for item in values if item.get("supervisor_id") == supervisor_id]
        return list(reversed(values[-limit:]))

    def events(self, session_id: str, limit: int = 40) -> list[dict[str, Any]]:
        return list(self._events.get(session_id, deque()))[-limit:]

    def digest(self, supervisor_id: str, target_session_id: str | None = None) -> str:
        config = self.get_supervisor(supervisor_id)
        if config is None:
            return ""
        targets = [target_session_id] if target_session_id else config.get("target_session_ids", [])
        lines = [
            f"监督配置：{config.get('name')}（{config.get('mode')}，自动暂停={config.get('auto_pause')}）",
            "以下是本地 Runtime 记录，不是模型推测：",
        ]
        for sid in targets:
            session = self.repo.sessions.get(sid)
            if session is None:
                continue
            lines.append(f"\n## Agent {session.name} ({sid}) 状态={session.status}")
            tasks = self.repo.tasks.list(session_id=sid, limit=5)
            for task in tasks[:3]:
                lines.append(
                    f"- 任务 {task.id} 《{task.title}》 状态={task.status} "
                    f"预算阻断={bool(task.progress.get('budget_blocked'))}"
                )
            for item in self.events(sid, limit=12):
                data = item.get("data") or {}
                summary = _event_summary(item.get("kind", ""), data)
                if summary:
                    lines.append(f"- [{item.get('timestamp', '')}] {summary}")
            for alert in self.alerts(supervisor_id=supervisor_id, limit=20):
                if alert.get("target_session_id") == sid:
                    lines.append(
                        f"- 告警 [{alert.get('severity')}] {alert.get('message')} {alert.get('detail', '')}"
                    )
        return "\n".join(lines)[:12_000]

    def ask(self, supervisor_id: str, question: str, target_session_id: str | None = None) -> None:
        config = self.get_supervisor(supervisor_id)
        if config is None:
            raise KeyError("监督配置不存在")
        prompt = (
            f"{self.digest(supervisor_id, target_session_id)}\n\n"
            f"用户问题：{question.strip()}\n"
            "请基于以上记录回答；不要调用工具，不要声称执行了未发生的操作。"
        )
        self.service.send_message(config["session_id"], prompt)

    # ---- background stall watch -----------------------------------------
    async def start(self) -> None:
        if self._watch_task is None or self._watch_task.done():
            self._closed = False
            self._watch_task = asyncio.create_task(self._watch(), name="supervisor-watch")

    async def stop(self) -> None:
        self._closed = True
        if self._watch_task is not None and not self._watch_task.done():
            self._watch_task.cancel()
            try:
                await self._watch_task
            except (asyncio.CancelledError, Exception):
                pass
        self._watch_task = None
        self.event_bus.unsubscribe(self._on_event)

    async def _watch(self) -> None:
        while not self._closed:
            try:
                await asyncio.sleep(30)
                self._check_stalls()
            except asyncio.CancelledError:
                break
            except Exception:  # noqa: BLE001
                continue

    def _check_stalls(self) -> None:
        now = datetime.now(timezone.utc).timestamp()
        for sid, configs in self._targets().items():
            session = self.repo.sessions.get(sid)
            if session is None or session.status not in {"running", "tool", "queued"}:
                continue
            recent = self._events.get(sid)
            last_ts = None
            if recent:
                try:
                    last_ts = datetime.fromisoformat(recent[-1]["timestamp"]).timestamp()
                except Exception:
                    last_ts = None
            if last_ts is not None and now - last_ts < 300:
                continue
            task = next(
                (t for t in self.repo.tasks.list(status="running", session_id=sid, limit=3)),
                None,
            )
            started = task.started_at if task else None
            if started:
                try:
                    if now - datetime.fromisoformat(started).timestamp() < 600:
                        continue
                except Exception:
                    pass
            self._alert(
                configs, sid, "no_progress", "info",
                "Agent 长时间处于执行中且没有新的本地执行事件，可能卡住或等待外部响应。",
                f"会话状态={session.status}",
            )


def _safe_data(data: dict[str, Any]) -> dict[str, Any]:
    try:
        text = json.dumps(data, ensure_ascii=False, default=str)
    except Exception:
        text = str(data)
    if len(text) > 4000:
        text = text[:4000] + "…"
    try:
        value = json.loads(text)
        return value if isinstance(value, dict) else {"value": value}
    except Exception:
        return {"value": redact(text)}


def _event_summary(kind: str, data: dict[str, Any]) -> str:
    if kind == "tool_call":
        call = data.get("tool_call") or {}
        return f"调用工具 {call.get('tool_name')}：{str(call.get('args'))[:180]}"
    if kind == "tool_result":
        call = data.get("tool_call") or {}
        return (
            f"工具 {call.get('tool_name')} 状态={call.get('status')} "
            f"exit={call.get('exit_code')} {str(call.get('error') or call.get('result_text') or '')[:180]}"
        )
    if kind == "turn_finished":
        return f"轮次结束：{data.get('status')} {str(data.get('error') or '')[:160]}"
    if kind == "session_status":
        return f"会话状态：{data.get('status')}"
    if kind == "delivery":
        return f"投递：{data.get('status')} {data.get('delivery_id', '')}"
    if kind == "task":
        return f"任务：{data.get('status')} {str(data.get('reason') or '')[:160]}"
    if kind == "error":
        return f"错误：{str(data.get('message') or '')[:200]}"
    return ""
