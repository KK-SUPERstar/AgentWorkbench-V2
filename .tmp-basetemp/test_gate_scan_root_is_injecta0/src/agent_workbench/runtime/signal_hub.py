from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from agent_workbench.domain.entities import Collaboration, utc_now
from agent_workbench.runtime.events import EventBus, RuntimeEvent
from agent_workbench.storage.repositories import Repository

# A peer that is running but has emitted nothing for this long is shown as
# unknown instead of pretending it is still generating.
SIGNAL_STALE_AFTER_S = 20.0

# Events that can change a peer snapshot. assistant_delta/tool_* only refresh
# liveness; they never create a model turn or a durable delivery.
SIGNAL_EVENT_KINDS = frozenset({
    "session_status",
    "turn_started",
    "turn_finished",
    "delivery",
    "assistant_delta",
    "tool_call",
    "tool_result",
})


def _parse_timestamp(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _age_seconds(value: str | None, now: datetime) -> float | None:
    parsed = _parse_timestamp(value)
    if parsed is None:
        return None
    return max(0.0, (now - parsed).total_seconds())


@dataclass(slots=True)
class PeerSignal:
    """Latest observable state for one member of a collaboration.

    This is a control-plane projection, not a message. It is intentionally
    ephemeral: the durable source of truth for messages remains `deliveries`.
    """

    collaboration_id: str
    session_id: str
    name: str
    status: str
    turn_id: str | None = None
    turn_status: str | None = None
    last_event_kind: str = "seed"
    last_event_at: str = field(default_factory=utc_now)
    pending_deliveries: int = 0
    last_delivery_status: str | None = None

    def age_seconds(self, now: datetime | None = None) -> float | None:
        return _age_seconds(self.last_event_at, now or datetime.now(timezone.utc))

    def is_stale(self, now: datetime | None = None) -> bool:
        if self.status not in ("running", "tool"):
            return False
        age = self.age_seconds(now)
        return age is None or age > SIGNAL_STALE_AFTER_S

    def to_dict(self, now: datetime | None = None) -> dict[str, Any]:
        moment = now or datetime.now(timezone.utc)
        age = self.age_seconds(moment)
        return {
            "collaboration_id": self.collaboration_id,
            "session_id": self.session_id,
            "name": self.name,
            "status": self.status,
            "turn_id": self.turn_id,
            "turn_status": self.turn_status,
            "last_event_kind": self.last_event_kind,
            "last_event_at": self.last_event_at,
            "last_event_age_s": round(age, 1) if age is not None else None,
            "pending_deliveries": self.pending_deliveries,
            "last_delivery_status": self.last_delivery_status,
            "stale": self.is_stale(moment),
        }


@dataclass(slots=True)
class _CollabState:
    collaboration_id: str
    status: str
    members: tuple[str, ...]
    edges: tuple[tuple[str, str], ...]
    signals: dict[str, PeerSignal]


class CollaborationSignalHub:
    """Ephemeral, collaboration-scoped peer status projection.

    The hub subscribes to the existing EventBus and keeps only the latest
    signal per member. It never stores message bodies, never calls a model and
    never wakes a worker. Delivery remains the job of DurableMessageBus.
    """

    def __init__(self, repo: Repository, event_bus: EventBus):
        self.repo = repo
        self.event_bus = event_bus
        self._collabs: dict[str, _CollabState] = {}
        self._by_session: dict[str, set[str]] = {}
        self._closed: set[str] = set()
        self._lock = threading.RLock()
        self._started = False
        # Subscribe before the Qt bridge is constructed. EventBus dispatches in
        # subscription order; the projection must be current when the UI's
        # listener runs for the same event.
        self.event_bus.subscribe(self._on_event)

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self.event_bus.subscribe(self._on_event)
        for collab in self.repo.collaborations.list(statuses=("running", "paused")):
            self.open(collab)

    def stop(self) -> None:
        self._started = False
        self.event_bus.unsubscribe(self._on_event)
        with self._lock:
            self._collabs.clear()
            self._by_session.clear()
            self._closed.clear()

    def open(self, collab: Collaboration) -> _CollabState | None:
        """Register a collaboration and seed signals from persisted state."""
        with self._lock:
            existing = self._collabs.get(collab.id)
            if existing is not None:
                existing.status = collab.status
                return existing
            self._closed.discard(collab.id)

            members = tuple(self.repo.collaborations.members(collab.id))
            if not members:
                members = tuple(dict.fromkeys(
                    sid for sid in (collab.initiator_session_id, collab.partner_session_id) if sid
                ))
            edges = tuple(
                (edge.source_session_id, edge.target_session_id)
                for edge in self.repo.collab_edges.list(collab.id)
            )
            signals: dict[str, PeerSignal] = {}
            for session_id in members:
                session = self.repo.sessions.get(session_id)
                if session is None:
                    continue
                turns = self.repo.turns.list_by_session(session_id, limit=1)
                latest = turns[-1] if turns else None
                last_event_at = utc_now()
                if latest is not None:
                    last_event_at = latest.finished_at or latest.started_at or latest.created_at
                signals[session_id] = PeerSignal(
                    collaboration_id=collab.id,
                    session_id=session_id,
                    name=session.name,
                    status=session.status,
                    turn_id=latest.id if latest else None,
                    turn_status=latest.status if latest else None,
                    last_event_kind="seed",
                    last_event_at=last_event_at,
                    pending_deliveries=self.repo.deliveries.pending_count(session_id),
                )
            state = _CollabState(
                collaboration_id=collab.id,
                status=collab.status,
                members=members,
                edges=edges,
                signals=signals,
            )
            self._collabs[collab.id] = state
            for session_id in members:
                self._by_session.setdefault(session_id, set()).add(collab.id)
            return state

    def close(self, collaboration_id: str) -> None:
        with self._lock:
            self._closed.add(collaboration_id)
            state = self._collabs.pop(collaboration_id, None)
            if state is None:
                return
            for session_id in state.members:
                collab_ids = self._by_session.get(session_id)
                if collab_ids is None:
                    continue
                collab_ids.discard(collaboration_id)
                if not collab_ids:
                    self._by_session.pop(session_id, None)

    def set_status(self, collaboration_id: str, status: str) -> None:
        if status in ("ended", "failed"):
            self.close(collaboration_id)
            return
        with self._lock:
            state = self._collabs.get(collaboration_id)
            if state is not None:
                state.status = status

    def snapshot(
        self,
        viewer_session_id: str,
        target_session_id: str | None = None,
        collaboration_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """Return authorized peers from one or all of the viewer's collaborations."""
        states = self._states_for_session(viewer_session_id)
        if collaboration_id:
            state = self._collabs.get(collaboration_id)
            states = [state] if state is not None and state.status in ("running", "paused") else []
        now = datetime.now(timezone.utc)
        payloads: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for state in states:
            if state is None or viewer_session_id not in state.members:
                continue
            peers = self._peers_for(state, viewer_session_id)
            if target_session_id:
                peers = [target_session_id] if target_session_id in peers else []
            for peer in peers:
                signal = state.signals.get(peer)
                if signal is None:
                    continue
                key = (state.collaboration_id, peer)
                if key in seen:
                    continue
                seen.add(key)
                item = signal.to_dict(now)
                if state.status == "paused" and item["status"] in ("running", "tool", "queued"):
                    item["status"] = "paused"
                payloads.append(item)
        return payloads

    def signals_for_session(
        self, session_id: str, collaboration_id: str | None = None
    ) -> list[dict[str, Any]]:
        """Return all latest signals for one member across its collaborations."""
        states = self._states_for_session(session_id)
        if collaboration_id:
            match = self._collabs.get(collaboration_id)
            states = [match] if match is not None else []
        result: list[dict[str, Any]] = []
        for state in states:
            if state is None or session_id not in state.members:
                continue
            signal = state.signals.get(session_id)
            if signal is None:
                continue
            item = signal.to_dict()
            if state.status == "paused" and item["status"] in ("running", "tool", "queued"):
                item["status"] = "paused"
            result.append(item)
        return result

    def _states_for_session(self, session_id: str) -> list[_CollabState]:
        with self._lock:
            collab_ids = list(self._by_session.get(session_id, set()))
            states = [self._collabs[cid] for cid in collab_ids if cid in self._collabs]
        if states:
            return states
        # Lazy fallback for startup/tests where the hub was opened late.
        collabs = self.repo.collaborations.active_for_session_all(session_id)
        return [
            self.open(collab) for collab in collabs
            if collab is not None and collab.id not in self._closed
        ]

    @staticmethod
    def _peers_for(state: _CollabState, viewer_session_id: str) -> list[str]:
        neighbors: list[str] = []
        for source, target in state.edges:
            if source == viewer_session_id:
                neighbors.append(target)
            elif target == viewer_session_id:
                neighbors.append(source)
        if not neighbors:
            # Older collaborations may predate the explicit edge table.
            neighbors = [sid for sid in state.members if sid != viewer_session_id]
        return list(dict.fromkeys(neighbors))

    def _on_event(self, event: RuntimeEvent) -> None:
        if event.kind == "collaboration":
            self._on_collaboration_event(event)
            return
        session_id = event.session_id
        if not session_id or event.kind not in SIGNAL_EVENT_KINDS:
            return
        with self._lock:
            states = self._states_for_session_locked(session_id)
            data = event.data
            event_collab = str(data.get("collaboration_id") or "")
            for state in states:
                if event_collab and state.collaboration_id != event_collab:
                    continue
                signal = state.signals.get(session_id)
                if signal is None:
                    continue
                signal.last_event_kind = event.kind
                signal.last_event_at = event.timestamp

                if event.kind == "session_status":
                    status = str(data.get("status") or signal.status)
                    if state.status == "running" or status not in ("running", "tool", "queued"):
                        signal.status = status
                    if signal.status in ("running", "tool"):
                        if signal.turn_status in (None, "completed", "failed", "cancelled", "interrupted"):
                            signal.turn_status = "running"
                elif event.kind == "turn_started":
                    if state.status == "running":
                        signal.status = "running"
                        signal.turn_id = str(data.get("turn_id") or "") or None
                        signal.turn_status = "running"
                elif event.kind == "turn_finished":
                    turn_status = str(data.get("status") or signal.turn_status or "")
                    signal.turn_status = turn_status or None
                    if turn_status == "failed":
                        signal.status = "failed"
                    elif turn_status in ("completed", "cancelled") and signal.status in (
                        "running", "tool", "queued"
                    ):
                        signal.status = "idle"
                elif event.kind == "delivery":
                    signal.last_delivery_status = str(data.get("status") or "") or None
                    signal.pending_deliveries = self.repo.deliveries.pending_count(session_id)
                elif event.kind == "tool_call":
                    if state.status == "running":
                        signal.status = "tool"
                elif event.kind == "tool_result":
                    # The model request starts after the tool result; keep "tool"
                    # until session_status/turn_finished says otherwise.
                    if state.status == "running" and signal.status == "queued":
                        signal.status = "tool"

    def _states_for_session_locked(self, session_id: str) -> list[_CollabState]:
        collab_ids = list(self._by_session.get(session_id, set()))
        return [self._collabs[cid] for cid in collab_ids if cid in self._collabs]

    def _on_collaboration_event(self, event: RuntimeEvent) -> None:
        data = event.data
        collab_data = data.get("collaboration")
        if not isinstance(collab_data, dict):
            collab_data = {}
        collaboration_id = str(
            data.get("collaboration_id") or collab_data.get("id") or ""
        )
        status = str(data.get("status") or collab_data.get("status") or "")
        if not collaboration_id:
            return
        with self._lock:
            state = self._collabs.get(collaboration_id)
            if status in ("ended", "failed"):
                self.close(collaboration_id)
                return
            if state is None:
                collab = self.repo.collaborations.get(collaboration_id)
                if collab is not None and status in ("started", "running", "paused", "resumed"):
                    self.open(collab)
                return
            if status in ("started", "resumed", "running"):
                state.status = "running"
            elif status == "paused":
                state.status = "paused"
