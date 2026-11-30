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
from agent_workbench.ui.topology_v2 import TopologyPage

root = Path(tempfile.mkdtemp())
db = Database(root / "topo.db")
apply_migrations(db)
repo = Repository(db)
bus = EventBus()
bus.set_journal(repo.events)
runtime = RuntimeManager(
    repo=repo,
    credentials=CredentialStore(repo.secrets),
    event_bus=bus,
    conversations=ConversationManager(root / "conv.db"),
    memory=MemoryService(root / "mem.db", project_id="topo-smoke"),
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
ids = []
for sid, name in (("s_a", "A"), ("s_b", "B"), ("s_c", "C")):
    repo.sessions.create(Session(
        id=sid, name=name, model_config_id=model.id, model_snapshot=model.snapshot(),
    ))
    ids.append(sid)
a, b, c = ids
collabs = []
for collab_id, partner in (("collab_one", b), ("collab_two", c)):
    collab = repo.collaborations.create(Collaboration(
        id=collab_id, mode="active", initiator_session_id=a,
        partner_session_id=partner, direction="two_way", status="running",
    ))
    for session_id in (a, partner):
        repo.collaborations.add_member(collab_id, session_id)
    repo.collab_edges.add(collab_id, a, partner)
    repo.collab_edges.add(collab_id, partner, a)
    collabs.append(collab)
# Multi-member collaboration without explicit edges: must not invent an
# initiator→partner line in the graph.
no_edge = repo.collaborations.create(Collaboration(
    id="collab_no_edges", mode="active", initiator_session_id=a,
    partner_session_id=b, direction="two_way", status="running",
))
for session_id in (a, b, c):
    repo.collaborations.add_member(no_edge.id, session_id)

app = QApplication([])
page = TopologyPage(service)
page.resize(1280, 760)
page.show()
page.refresh()
print("NODES", len(page.view.nodes), flush=True)
print("EDGES", len(page.view.edges), flush=True)
assert len(page.view.nodes) == 3, page.view.nodes.keys()
assert len(page.view.edges) == 4, len(page.view.edges)
lanes = sorted(edge.lane for edge in page.view.edges)
assert lanes == [0, 0, 1, 1], lanes
collab_ids = {edge.collaboration.id for edge in page.view.edges}
assert collab_ids == {collab.id for collab in collabs}, collab_ids
assert "collab_no_edges" not in collab_ids
assert page.view.nodes[a].collab_count == 2
assert page.view.nodes[b].collab_count == 1
assert page.view.nodes[c].collab_count == 1
assert "2 个协作" in page.subtitle.text(), page.subtitle.text()
assert "4 条有向边" in page.subtitle.text(), page.subtitle.text()
print("TOPOLOGY_SMOKE_OK", len(page.view.nodes), len(page.view.edges), page.subtitle.text(), flush=True)
page.close()
