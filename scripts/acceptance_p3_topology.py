"""P3 acceptance: real-model sequential, cyclic and broadcast topologies."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".acceptance" / "p3_topology"
OUT = ROOT / "artifacts" / "acceptance" / "p3_topology.json"
PROVIDERS = ROOT / ".p0tmp" / "providers.json"


async def run_case(service, model, name, edges, max_deliveries, expected_pairs):
    sessions = [service.create_session(name=f"P3-{name}-{i}", model_config_id=model.id) for i in range(3)]
    a, b, c = sessions
    ids = [a.id, b.id, c.id]
    edge_ids = [(ids[i], ids[j]) for i, j in edges]
    collab = await service.start_collaboration(
        initiator_session_id=a.id, partner_session_id=b.id,
        mode="relay", direction="two_way",
        initial_task="Reply with exactly: TOPO-OK. Do not call tools.",
        max_deliveries=max_deliveries,
        member_session_ids=ids, edges=edge_ids,
    )
    deadline = asyncio.get_running_loop().time() + 240
    while asyncio.get_running_loop().time() < deadline:
        rows = service.repo.db.query(
            "SELECT sender_session_id,recipient_session_id,status FROM deliveries "
            "WHERE collaboration_id=? ORDER BY created_at", (collab.id,)
        )
        turns = service.repo.db.query(
            "SELECT status FROM turns WHERE collaboration_id=?", (collab.id,)
        )
        if (
            len(rows) >= len(expected_pairs)
            and len(turns) >= len(expected_pairs) + 1
            and all(r["status"] == "completed" for r in rows)
            and all(t["status"] == "completed" for t in turns)
        ):
            break
        await asyncio.sleep(0.5)
    rows = service.repo.db.query(
        "SELECT sender_session_id,recipient_session_id,status FROM deliveries "
        "WHERE collaboration_id=? ORDER BY created_at", (collab.id,)
    )
    turns = service.repo.db.query(
        "SELECT session_id,status,error FROM turns WHERE collaboration_id=?", (collab.id,)
    )
    actual_pairs = [(r["sender_session_id"], r["recipient_session_id"]) for r in rows]
    if service.repo.collaborations.get(collab.id).status == "running":
        service.stop_collaboration(collab.id, "P3 topology acceptance complete")
    return {
        "name": name,
        "collaboration_id": collab.id,
        "expected_pairs": len(expected_pairs),
        "actual_pairs": len(actual_pairs),
        "pairs_match": actual_pairs == [(ids[i], ids[j]) for i, j in edges],
        "delivery_statuses": [r["status"] for r in rows],
        "turn_statuses": [t["status"] for t in turns],
        "ok": (
            actual_pairs == [(ids[i], ids[j]) for i, j in edges]
            and all(r["status"] == "completed" for r in rows)
            and len(turns) == len(expected_pairs) + 1
            and all(t["status"] == "completed" for t in turns)
        ),
    }


async def main() -> int:
    if DATA.exists():
        shutil.rmtree(DATA)
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(DATA)
    provider = json.loads(PROVIDERS.read_text(encoding="utf-8"))["DeepSeek"]
    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import ModelConfig

    service = AppService.create()
    await service.start()
    model = service.save_model(ModelConfig(
        id="", display_name="DeepSeek P3 Topology", provider="deepseek",
        base_url=provider["base"], model_id=provider["model"],
        context_limit=128_000, max_output=256, timeout_s=180,
        params={"temperature": 0.2},
    ), api_key=provider["key"])
    cases = []
    cases.append(await run_case(service, model, "sequential", [(0, 1), (1, 2)], 4,
                                [(0, 1), (1, 2)]))
    cases.append(await run_case(service, model, "cycle", [(0, 1), (1, 2), (2, 0)], 3,
                                [(0, 1), (1, 2), (2, 0)]))
    cases.append(await run_case(service, model, "broadcast", [(0, 1), (0, 2)], 2,
                                [(0, 1), (0, 2)]))
    result = {"ok": all(c["ok"] for c in cases), "cases": cases}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    await service.shutdown()
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
