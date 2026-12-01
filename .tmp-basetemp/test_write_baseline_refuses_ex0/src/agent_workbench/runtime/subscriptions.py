from __future__ import annotations

import asyncio
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Any, Callable

from agent_workbench.domain.entities import SessionEvent, SessionInboxItem, SessionSubscription, utc_now
from agent_workbench.runtime.events import EventBus, RuntimeEvent
from agent_workbench.storage.repositories import Repository
from agent_workbench.utils.ids import new_id

WakeCallback = Callable[[str, list[str]], None]


def _event_source(event: RuntimeEvent, payload: dict[str, Any]) -> str | None:
    for key in ("source_session_id", "sender_session_id"):
        value = payload.get(key) or event.data.get(key)
        if value:
            return str(value)
    return event.session_id


def _as_session_event(event: RuntimeEvent, seq: int) -> SessionEvent:
    source_id = _event_source(event, event.data)
    return SessionEvent(
        seq=seq,
        event_id=event.event_id,
        kind=event.kind,
        session_id=event.session_id,
        source_session_id=source_id,
        collaboration_id=str(event.data.get("collaboration_id") or "") or None,
        turn_id=str(event.data.get("turn_id") or "") or None,
        task_id=str(event.data.get("task_id") or "") or None,
        status=str(event.data.get("status") or "") or None,
        trace_id=str(event.data.get("trace_id") or "") or None,
        correlation_id=str(event.data.get("correlation_id") or "") or None,
        causation_id=str(event.data.get("causation_id") or "") or None,
        root_turn_id=str(event.data.get("root_turn_id") or "") or None,
        chain_depth=int(event.data.get("chain_depth", 0) or 0),
        payload=dict(event.data),
        created_at=event.timestamp,
    )


class SubscriptionRuntime:
    """Durable event matching and wake scheduling.

    It is deliberately separate from EventBus and SessionWorker:
      - EventBus never calls a model;
      - observe writes an inbox row and stops;
      - wake is explicit, filtered, rate-limited and eventually asks the
        existing SessionWorker to run one serialized Turn.
    """

    def __init__(self, repo: Repository, event_bus: EventBus, wake: WakeCallback | None = None):
        self.repo = repo
        self.event_bus = event_bus
        self.wake = wake
        self._started = False
        self._lock = threading.RLock()
        self._pending: dict[str, list[str]] = defaultdict(list)
        self._tasks: dict[str, asyncio.Task] = {}
        self._cleanup_task: asyncio.Task | None = None
        self._last_wake: dict[str, float] = {}
        self._wake_windows: dict[str, deque[float]] = defaultdict(deque)
        self.event_bus.subscribe(self._on_event)

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self.event_bus.subscribe(self._on_event)
        self.repo.subscriptions.cleanup_wake_ledger()
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        if loop is not None:
            self._cleanup_task = loop.create_task(
                self._cleanup_loop(), name="subscription-wake-ledger-cleanup"
            )
        self.scan_pending()

    def stop(self) -> None:
        self._started = False
        self.event_bus.unsubscribe(self._on_event)
        with self._lock:
            for task in self._tasks.values():
                task.cancel()
            self._tasks.clear()
            self._pending.clear()
        if self._cleanup_task is not None:
            self._cleanup_task.cancel()
            self._cleanup_task = None

    async def _cleanup_loop(self) -> None:
        try:
            while self._started:
                await asyncio.sleep(6 * 60 * 60)
                self.repo.subscriptions.cleanup_wake_ledger()
        except asyncio.CancelledError:
            return

    def scan_pending(self) -> int:
        """Re-schedule durable wake inbox rows; never calls the model here."""
        if not self._started:
            return 0
        scheduled = 0
        for item in self.repo.subscriptions.pending_wake():
            sub = self.repo.subscriptions.get(item.subscription_id)
            if sub is None or not sub.enabled or sub.trigger_mode != "wake":
                continue
            if not self._wake_authorized(sub):
                continue
            self._queue_wake(sub, item)
            scheduled += 1
        return scheduled

    def _wake_authorized(self, sub: SessionSubscription) -> bool:
        if sub.trigger_mode != "wake":
            return False
        if self.repo.subscriptions.has_wake_grant(sub.id):
            return True
        self._mark_blocked(sub, "no_grant")
        return False

    def backfill(self, subscription_id: str, *, limit: int = 500) -> int:
        """Replay durable events after a subscription's initial cursor.

        Called only when the subscription was created with an explicit cursor
        or historical start time; default subscriptions start at 'now'.
        """
        sub = self.repo.subscriptions.get(subscription_id)
        if sub is None or not sub.enabled:
            return 0
        matched_count = 0
        for event in self.repo.events.list_after(
            sub.cursor_seq, collaboration_id=sub.collaboration_id, limit=limit
        ):
            source_id = event.source_session_id or event.session_id
            if source_id == sub.subscriber_session_id:
                continue
            matched = self._matches(sub, event, source_id)
            if matched and not self.repo.subscriptions.edge_allows(sub, event):
                matched = False
            if matched and sub.trigger_mode == "wake" and not self._wake_authorized(sub):
                self.repo.subscriptions.record_event(sub, event, matched=False)
                continue
            status = "queued" if matched and sub.trigger_mode == "wake" else "observed"
            if matched and sub.trigger_mode == "wake":
                depth = int(event.payload.get("chain_depth", 0) or 0)
                if depth > sub.max_chain_depth:
                    item = self.repo.subscriptions.record_event(
                        sub, event, matched=True, status="blocked"
                    )
                    if item is not None:
                        self._emit_blocked(sub, item, "超过最大因果链深度")
                    continue
                if self.repo.subscriptions.pending_count(sub.id) >= sub.max_inbox_pending:
                    self._block(sub, "订阅收件箱达到背压上限，停止补读")
                    continue
            item = self.repo.subscriptions.record_event(
                sub, event, matched=matched, status=status
            )
            if item is None or not matched:
                continue
            matched_count += 1
            if sub.trigger_mode == "wake":
                self._queue_wake(sub, item)
        return matched_count

    def _on_event(self, event: RuntimeEvent) -> None:
        if not self._started or event.kind in ("subscription_blocked", "subscription"):
            return
        seq = event.seq
        if seq is None:
            # Standalone EventBus tests may not attach the production journal.
            seq = self.repo.events.append(
                event_id=event.event_id,
                kind=event.kind,
                session_id=event.session_id,
                collaboration_id=str(event.data.get("collaboration_id") or "") or None,
                turn_id=str(event.data.get("turn_id") or "") or None,
                task_id=str(event.data.get("task_id") or "") or None,
                status=str(event.data.get("status") or "") or None,
                payload=event.data,
            )
        if seq is None:
            return
        session_event = _as_session_event(event, seq)
        source_id = _event_source(event, event.data)
        for sub in self.repo.subscriptions.list(enabled_only=True):
            if sub.subscriber_session_id == source_id:
                continue
            matched = self._matches(sub, session_event, source_id)
            if matched and not self.repo.subscriptions.edge_allows(sub, session_event):
                matched = False
            if matched and sub.trigger_mode == "wake" and not self._wake_authorized(sub):
                self.repo.subscriptions.record_event(sub, session_event, matched=False)
                continue
            if matched and sub.trigger_mode == "wake":
                status = "queued"
            else:
                status = "observed"
            if matched and sub.trigger_mode == "wake":
                if self.repo.subscriptions.pending_count(sub.id) >= sub.max_inbox_pending:
                    self._block(sub, "订阅收件箱达到背压上限，停止入队")
                    self.repo.subscriptions.record_event(
                        sub, session_event, matched=False
                    )
                    continue
                depth = int(session_event.payload.get("chain_depth", 0) or 0)
                if depth > sub.max_chain_depth:
                    item = self.repo.subscriptions.record_event(
                        sub, session_event, matched=True, status="blocked"
                    )
                    if item is not None:
                        self._emit_blocked(sub, item, "超过最大因果链深度")
                    continue
            item = self.repo.subscriptions.record_event(
                sub, session_event, matched=matched, status=status
            )
            if item is None or not matched:
                continue
            if sub.trigger_mode == "wake":
                # Queue every matched event into the batch. Cooldown, rate
                # limit and max_events_per_wake are enforced once in
                # _flush_after, immediately before the real wake.
                self._queue_wake(sub, item)

    @staticmethod
    def _matches(sub: SessionSubscription, event: SessionEvent, source_id: str | None) -> bool:
        if sub.expires_at and sub.expires_at <= utc_now():
            return False
        if sub.event_kinds and event.kind not in sub.event_kinds:
            return False
        if sub.source_session_ids and source_id not in sub.source_session_ids:
            return False
        if sub.collaboration_id and event.collaboration_id and event.collaboration_id != sub.collaboration_id:
            return False
        payload = event.payload
        statuses = sub.filter.get("statuses") or sub.filter.get("status") or []
        if isinstance(statuses, str):
            statuses = [statuses]
        if statuses and str(event.status or payload.get("status") or "") not in {str(item) for item in statuses}:
            return False
        task_ids = sub.filter.get("task_ids") or []
        if task_ids and str(event.task_id or payload.get("task_id") or "") not in {str(item) for item in task_ids}:
            return False
        collaboration_ids = sub.filter.get("collaboration_ids") or []
        if collaboration_ids and str(event.collaboration_id or payload.get("collaboration_id") or "") not in {
            str(item) for item in collaboration_ids
        }:
            return False
        tool_names = sub.filter.get("tool_names") or []
        if tool_names and str(payload.get("tool_name") or "") not in {str(item) for item in tool_names}:
            return False
        return True

    def _can_wake(self, sub: SessionSubscription) -> bool:
        now = time.monotonic()
        if sub.cooldown_s:
            last = self._last_wake.get(sub.id, 0.0)
            if last and now - last < sub.cooldown_s:
                return False
            if sub.last_wake_at:
                try:
                    last_dt = datetime.fromisoformat(sub.last_wake_at)
                    if last_dt.tzinfo is None:
                        last_dt = last_dt.replace(tzinfo=timezone.utc)
                    elapsed = (datetime.now(timezone.utc) - last_dt).total_seconds()
                    if 0 <= elapsed < sub.cooldown_s:
                        return False
                except (TypeError, ValueError):
                    pass
        if self.repo.subscriptions.count_recent_wake_batches(
            sub.id, seconds=60
        ) >= max(1, sub.max_wakes_per_minute):
            return False
        window = self._wake_windows[sub.id]
        cutoff = now - 60.0
        while window and window[0] < cutoff:
            window.popleft()
        if len(window) >= max(1, sub.max_wakes_per_minute):
            return False
        self._last_wake[sub.id] = now
        window.append(now)
        return True

    def _queue_wake(self, sub: SessionSubscription, item: SessionInboxItem) -> None:
        self._schedule_pending(
            sub, [item.id], max(0, sub.batch_window_ms) / 1000.0
        )

    def _schedule_pending(
        self, sub: SessionSubscription, ids: list[str], delay: float
    ) -> None:
        if not ids:
            return
        with self._lock:
            existing = self._pending[sub.id]
            self._pending[sub.id] = list(dict.fromkeys([*ids, *existing]))
            if sub.id in self._tasks and not self._tasks[sub.id].done():
                return
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                return
            self._tasks[sub.id] = loop.create_task(
                self._flush_after(sub.id, max(0.0, delay)),
                name=f"subscription-wake-{sub.id}",
            )

    async def _flush_after(self, subscription_id: str, delay: float) -> None:
        ids: list[str] = []
        batch: list[str] = []
        retry_ids: list[str] = []
        try:
            if delay:
                await asyncio.sleep(delay)
            with self._lock:
                ids = list(self._pending.pop(subscription_id, []))
                self._tasks.pop(subscription_id, None)
            if not ids:
                return
            sub = self.repo.subscriptions.get(subscription_id)
            if sub is None or not sub.enabled or sub.trigger_mode != "wake":
                self._release_ledgers(ids)
                return
            if not self._wake_authorized(sub):
                return
            if not self._can_wake(sub):
                retry_ids = ids
                self._schedule_pending(
                    sub, retry_ids, self._wake_retry_delay(sub)
                )
                return
            limit = max(1, sub.max_events_per_wake)
            batch = ids[:limit]
            remaining = ids[limit:]
            claimed_ids: list[str] = []
            for inbox_id in batch:
                item = self.repo.inbox.get(inbox_id)
                if item is None:
                    continue
                if not self.repo.subscriptions.claim_wake_ledger(
                    sub.subscriber_session_id, item.event_id, sub.id
                ):
                    self.repo.inbox.mark_status(item.id, "suppressed", "duplicate_wake")
                    continue
                claimed_ids.append(item.id)
            if claimed_ids:
                if self.wake is not None:
                    self.wake(sub.subscriber_session_id, claimed_ids)
                self.repo.subscriptions.record_wake(sub.id)
                sub.last_wake_at = utc_now()
                self.event_bus.emit(
                    "subscription", sub.subscriber_session_id,
                    subscription_id=sub.id, status="wake", event_count=len(claimed_ids),
                )
            if remaining:
                self._schedule_pending(sub, remaining, 0.0)
            else:
                with self._lock:
                    later = list(self._pending.pop(sub.id, []))
                if later:
                    self._schedule_pending(sub, later, 0.0)
        except asyncio.CancelledError:
            if ids and not batch:
                self._schedule_pending_by_id(subscription_id, ids, 1.0)
            return
        except Exception as exc:  # noqa: BLE001
            self._release_ledgers(ids)
            self.event_bus.emit(
                "subscription_blocked", None,
                subscription_id=subscription_id,
                status="wake_failed",
                error=f"{type(exc).__name__}: {exc}",
            )

    def _wake_retry_delay(self, sub: SessionSubscription) -> float:
        return max(1.0, float(sub.cooldown_s or 0)) if sub.cooldown_s else 60.0

    def _schedule_pending_by_id(
        self, subscription_id: str, ids: list[str], delay: float
    ) -> None:
        sub = self.repo.subscriptions.get(subscription_id)
        if sub is not None:
            self._schedule_pending(sub, ids, delay)

    def _release_ledgers(self, ids: list[str]) -> None:
        for inbox_id in ids:
            item = self.repo.inbox.get(inbox_id)
            if item is not None:
                self.repo.subscriptions.release_wake_ledger(item.session_id, item.event_id)

    def _block(self, sub: SessionSubscription, reason: str) -> None:
        self._mark_blocked(sub, reason)

    def _mark_blocked(
        self, sub: SessionSubscription, reason: str, item: SessionInboxItem | None = None
    ) -> None:
        current = self.repo.subscriptions.get(sub.id) or sub
        changed = current.status != "blocked" or current.status_reason != reason
        if changed:
            self.repo.subscriptions.set_status(sub.id, "blocked", reason)
        if item is not None:
            self.repo.inbox.mark_status(item.id, "blocked", reason)
        if changed:
            self.event_bus.emit(
                "subscription_blocked", sub.subscriber_session_id,
                subscription_id=sub.id, inbox_id=item.id if item else None,
                status="blocked", reason=reason,
                chain_depth=item.payload.get("chain_depth") if item else None,
            )

    def _emit_blocked(self, sub: SessionSubscription, item: SessionInboxItem, reason: str) -> None:
        self._mark_blocked(sub, reason, item=item)

    def status_for_session(self, session_id: str) -> dict[str, Any]:
        subs = self.repo.subscriptions.list(subscriber_session_id=session_id)
        if not subs:
            return {"state": "not_subscribed", "total": 0, "watching": 0, "paused": 0, "blocked": 0}
        watching = sum(1 for sub in subs if sub.enabled and sub.trigger_mode in ("observe", "wake"))
        paused = sum(1 for sub in subs if not sub.enabled)
        blocked_subs = [sub for sub in subs if sub.status == "blocked"]
        blocked_inbox = self.repo.inbox.list_for_session(session_id, statuses=("blocked",))
        reasons = list(dict.fromkeys(
            [sub.status_reason for sub in blocked_subs if sub.status_reason]
            + [item.error for item in blocked_inbox if item.error]
        ))
        return {
            "state": "blocked" if (blocked_subs or blocked_inbox) else (
                "paused" if paused and not watching else ("watching" if watching else "paused")
            ),
            "total": len(subs),
            "watching": watching,
            "paused": paused,
            "blocked": len(blocked_subs) + len(blocked_inbox),
            "reasons": reasons,
            "last_wake_at": max((sub.last_wake_at or "" for sub in subs), default="") or None,
        }
