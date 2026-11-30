import os
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from agent_workbench.application.service import AppService
from agent_workbench.domain.entities import Collaboration, ModelConfig, Session
from agent_workbench.runtime.conversation import ConversationManager
from agent_workbench.runtime.events import EventBus
from agent_workbench.runtime.manager import RuntimeManager
from agent_workbench.runtime.memory import MemoryService
from agent_workbench.security.credentials import CredentialStore
from agent_workbench.storage.database import Database
from agent_workbench.storage.migrations import apply_migrations
from agent_workbench.storage.repositories import Repository
from agent_workbench.ui.subscription_dialog import SubscriptionDialog
from agent_workbench.ui.task_dialogs import RecoveryDialog

root = Path(tempfile.mkdtemp())
db = Database(root / "ui.db")
apply_migrations(db)
repo = Repository(db)
bus = EventBus()
bus.set_journal(repo.events)
runtime = RuntimeManager(
    repo=repo,
    credentials=CredentialStore(repo.secrets),
    event_bus=bus,
    conversations=ConversationManager(root / "conv.db"),
    memory=MemoryService(root / "mem.db", project_id="ui-r4"),
)
service = AppService(
    repo=repo,
    credentials=CredentialStore(repo.secrets),
    conversations=ConversationManager(root / "conv.db"),
    event_bus=bus,
    runtime=runtime,
)
model = repo.models.create(ModelConfig(
    id="m1", display_name="Test", provider="deepseek",
    base_url="https://api.deepseek.com", model_id="deepseek-v4-pro",
))
for sid, name in (("s_a", "A"), ("s_b", "B")):
    repo.sessions.create(Session(
        id=sid, name=name, model_config_id=model.id, model_snapshot=model.snapshot(),
    ))
collab = repo.collaborations.create(Collaboration(
    id="collab_ui", mode="active", initiator_session_id="s_a",
    partner_session_id="s_b", direction="two_way", status="running",
))
for sid in ("s_a", "s_b"):
    repo.collaborations.add_member(collab.id, sid)
repo.collab_edges.add(collab.id, "s_a", "s_b")
repo.collab_edges.add(collab.id, "s_b", "s_a")

app = QApplication([])
bus.emit("session_status", "s_a", status="running", collaboration_id=collab.id)
bus.emit("session_status", "s_a", status="tool", collaboration_id=collab.id)
try:
    service.create_subscription(
        subscriber_session_id="s_b",
        collaboration_id=collab.id,
        source_session_ids=["s_a"],
        trigger_mode="wake",
        wake_authorized=False,
    )
    raise AssertionError("wake without explicit authorization must be rejected")
except ValueError as exc:
    assert "显式授权" in str(exc), exc
print("WAKE_GUARD_OK", flush=True)

dialog = SubscriptionDialog(service, "s_b")
assert dialog.collab.count() == 1
assert dialog.sources.count() == 1, dialog.sources.count()
dialog.sources.item(0).setSelected(True)
dialog.mode.setCurrentIndex(1)
dialog.wake_grant.setChecked(True)
dialog.backfill.setCurrentIndex(1)
dialog._create()
subs = service.list_subscriptions("s_b")
assert len(subs) == 1, subs
assert subs[0].trigger_mode == "wake"
assert repo.subscriptions.has_wake_grant(subs[0].id)
assert dialog.existing.count() == 1
assert len(service.subscription_inbox("s_b")) == 2, service.subscription_inbox("s_b")
print("SUBSCRIBE_UI_OK", subs[0].id, subs[0].status, subs[0].cursor_seq, flush=True)

dialog.existing.setCurrentRow(0)
dialog._toggle()
assert repo.subscriptions.get(subs[0].id).enabled is False
dialog._toggle()
assert repo.subscriptions.get(subs[0].id).enabled is True
print("SUBSCRIBE_PAUSE_RESUME_OK", flush=True)

repo.turns.create(
    turn_id="turn_ui_recovery", session_id="s_b", trigger="user", status="running",
)
repo.turns.mark_interrupted()
recovery = RecoveryDialog(service)
assert recovery.turns.rowCount() == 1, recovery.turns.rowCount()
assert recovery.turns.item(0, 0).text() == "turn_ui_recovery"
recovery._resolve_turn("confirmed_done")
assert service.pending_turn_verifications() == []
assert repo.turns.get("turn_ui_recovery").status == "completed"
print("RECOVERY_UI_OK", flush=True)

dialog.close()
recovery.close()
print("SESSION_CENTRIC_UI_OK", flush=True)
