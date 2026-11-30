from __future__ import annotations

import asyncio
import json

from agent_workbench.adapters.web_profiles import WebSessionStore


class SessionDeletionService:
    def __init__(self, service):
        self.service = service
        self.db = service.repo.db
        self.lock = asyncio.Lock()

    @staticmethod
    def _mode_from_flag(keep_memory: bool) -> str:
        return "keep" if keep_memory else "purge_session_only"

    async def recover(self):
        pending = self.db.query("SELECT * FROM session_deletions WHERE completed_at IS NULL")
        self.service.runtime.deleting_sessions.update(row["session_id"] for row in pending)
        for row in pending:
            try:
                await self.delete(
                    row["session_id"],
                    memory_mode=self._mode_from_flag(bool(row["keep_memory"])),
                )
            except Exception as exc:
                self.service.event_bus.emit("error", row["session_id"], message=f"会话删除待重试：{exc}")

    async def delete(self, sid: str, *, memory_mode: str = "purge_session_only", keep_memory: bool | None = None):
        async with self.lock:
            # Backward compatibility: legacy boolean callers map keep_memory
            # True -> keep, False -> purge_session_only.
            if keep_memory is not None:
                memory_mode = self._mode_from_flag(keep_memory)
            if memory_mode not in ("keep", "purge_session_only", "purge_all"):
                raise ValueError("memory_mode 必须是 keep / purge_session_only / purge_all")
            session = self.service.repo.sessions.get(sid)
            if session is None:
                return
            keep_flag = int(memory_mode == "keep")
            self.db.execute("INSERT OR IGNORE INTO session_deletions(session_id, keep_memory) VALUES (?,?)",
                            (sid, keep_flag))
            # Retry the originally confirmed choice, including after process restart.
            original_choice = self.db.scalar("SELECT keep_memory FROM session_deletions WHERE session_id=?", (sid,))
            if bool(original_choice) != bool(keep_flag):
                mode = "保留" if original_choice else "抹除"
                raise ValueError(f"上次已确认{mode}会话专属记忆，请按原选项重试。")
            self._purge_memory_m0(sid, memory_mode)
            runtime = self.service.runtime
            runtime.deleting_sessions.add(sid)
            worker = runtime.workers.get(sid)
            if worker:
                await worker.shutdown()
                runtime.workers.pop(sid, None)

            memory = self.service.memory
            prefix = memory.session_scope(sid) + "/"
            records = await memory.list_records(prefix)
            if memory_mode == "keep" and records:
                files = {r.path.removeprefix(prefix): r.content for r in records}
                self.db.execute(
                    "INSERT OR IGNORE INTO archived_session_memories VALUES (?,?,?,?,?)",
                    (sid, session.name, session.agent_snapshot.get("name", ""), session.workspace_path or "",
                     json.dumps(files, ensure_ascii=False)),
                )
            for record in records:
                await memory.store.delete(record.path, expected_version=record.version)
            await self.service.conversations.reset(sid)
            from agent_workbench.adapters.codex_native import CodexThreadStore

            CodexThreadStore().clear(sid)
            WebSessionStore().clear(sid)
            collaborations = self.db.query("SELECT collaboration_id FROM collaboration_members WHERE session_id=?", (sid,))
            self._finish(sid)
            for row in collaborations:
                cid = row["collaboration_id"]
                runtime.signals.close(cid)
                remaining = self.service.repo.collaborations.get(cid)
                if remaining and remaining.status in ("running", "paused"):
                    runtime.signals.open(remaining)
            runtime.deleting_sessions.discard(sid)
            self.service.event_bus.emit("session_deleted", sid)

    def _purge_memory_m0(self, sid: str, memory_mode: str) -> None:
        """Long-term memory cleanup for session deletion (M0 tables).

        - keep: nothing touched.
        - purge_session_only: delete the session's own space entries and all of
          its grants; project/workgroup shared entries are preserved.
        - purge_all: additionally archive the session space; shared spaces still
          untouched.
        """
        if memory_mode == "keep":
            return
        repo = self.service.repo
        space = repo.memory.spaces.find("session", owner_id=sid)
        space_id = space["id"] if space else None
        if space is not None:
            repo.memory.entries.delete_for_space(space_id)
        repo.memory.grants.delete_for_session(sid)
        if memory_mode == "purge_all" and space is not None:
            repo.memory.spaces.archive(space_id)
        repo.memory.access_log.add(
            session_id=sid, space_id=space_id, action="delete",
            reason=f"会话删除：{memory_mode}", source="policy",
        )

    def _finish(self, sid):
        with self.db.transaction() as conn:
            # The original pair are required foreign keys. Preserve the remaining
            # graph of a multi-member collaboration and pause it for review.
            for group in conn.execute("SELECT * FROM collaborations WHERE initiator_session_id=? "
                                      "OR partner_session_id=?", (sid, sid)).fetchall():
                surviving = [row[0] for row in conn.execute(
                    "SELECT session_id FROM collaboration_members WHERE collaboration_id=? AND session_id<>? "
                    "ORDER BY created_at,session_id", (group["id"], sid))]
                if len(surviving) >= 2:
                    initiator, partner = group["initiator_session_id"], group["partner_session_id"]
                    if initiator == sid:
                        initiator = next(member for member in surviving if member != partner)
                    else:
                        partner = next(member for member in surviving if member != initiator)
                    conn.execute("UPDATE collaborations SET initiator_session_id=?,partner_session_id=?,"
                                 "status=CASE WHEN status='running' THEN 'paused' ELSE status END WHERE id=?",
                                 (initiator, partner, group["id"]))
            supervisors = conn.execute("SELECT value FROM settings WHERE key='supervisors'").fetchone()
            if supervisors:
                configs = [c for c in json.loads(supervisors["value"]) if c.get("session_id") != sid]
                for config in configs:
                    config["target_session_ids"] = [s for s in config.get("target_session_ids", []) if s != sid]
                conn.execute("UPDATE settings SET value=? WHERE key='supervisors'", (json.dumps(configs),))
            for sub in conn.execute("SELECT id,source_session_ids_json FROM session_subscriptions").fetchall():
                sources = json.loads(sub["source_session_ids_json"])
                if sid in sources:
                    remaining = [source for source in sources if source != sid]
                    if remaining:
                        conn.execute("UPDATE session_subscriptions SET source_session_ids_json=? WHERE id=?",
                                     (json.dumps(remaining), sub["id"]))
                    else:
                        conn.execute("DELETE FROM session_subscriptions WHERE id=?", (sub["id"],))
            conn.execute("DELETE FROM session_inbox WHERE event_seq IN (SELECT seq FROM session_events "
                         "WHERE session_id=? OR source_session_id=?)", (sid,sid))
            conn.execute("DELETE FROM session_wake_ledger WHERE event_id IN (SELECT event_id FROM session_events "
                         "WHERE session_id=? OR source_session_id=?)", (sid,sid))
            conn.execute("DELETE FROM session_events WHERE session_id=? OR source_session_id=?", (sid,sid))
            conn.execute("DELETE FROM recovery_actions WHERE delivery_id IN (SELECT id FROM deliveries "
                         "WHERE sender_session_id=? OR recipient_session_id=? OR collaboration_id IN "
                         "(SELECT id FROM collaborations WHERE initiator_session_id=? OR partner_session_id=?))",
                         (sid,) * 4)
            conn.execute("DELETE FROM deliveries WHERE sender_session_id=? OR recipient_session_id=?", (sid,sid))
            conn.execute("DELETE FROM collaboration_edges WHERE source_session_id=? OR target_session_id=?", (sid,sid))
            conn.execute("DELETE FROM execution_events WHERE session_id=?", (sid,))
            conn.execute("DELETE FROM external_effects WHERE session_id=?", (sid,))
            conn.execute("UPDATE tasks SET status='cancelled' WHERE owner_session_id=? "
                         "AND status IN ('draft','running','paused','queued') "
                         "AND NOT EXISTS (SELECT 1 FROM task_sessions WHERE task_id=tasks.id AND session_id<>?)",
                         (sid, sid))
            conn.execute("UPDATE tasks SET owner_session_id=NULL WHERE owner_session_id=?", (sid,))
            conn.execute("DELETE FROM sessions WHERE id=?", (sid,))
            conn.execute("UPDATE session_deletions SET completed_at=CURRENT_TIMESTAMP WHERE session_id=?", (sid,))

    def archives(self):
        return [dict(row) for row in self.db.query(
            "SELECT a.*,d.completed_at FROM archived_session_memories a JOIN session_deletions d "
            "USING(session_id) WHERE d.completed_at IS NOT NULL ORDER BY d.completed_at DESC"
        )]

    def purge_archive(self, sid):
        self.db.execute("DELETE FROM archived_session_memories WHERE session_id=? AND session_id IN "
                        "(SELECT session_id FROM session_deletions WHERE completed_at IS NOT NULL)", (sid,))

    async def import_archive(self, sid, target_scope):
        async with self.lock:
            service = self.service
            allowed = {service.memory.session_scope(s.id) for s in service.list_sessions()
                       if s.id not in service.runtime.deleting_sessions}
            allowed.update(f"agent-{a.id}" for a in service.list_agents())
            if target_scope not in allowed:
                raise ValueError("请选择有效会话或 Agent")
            archive = next(a for a in self.archives() if a["session_id"] == sid)
            store = service.memory.store
            missing = {}
            for relative, content in json.loads(archive["files_json"]).items():
                path = f"{target_scope}/{relative}"
                current = await store.read(path, max_chars=len(content) + 1)
                if current and current.content == content:
                    continue
                if current:
                    raise ValueError(f"目标已有同名记忆：{relative}")
                missing[path] = content
            for path, content in missing.items():
                await store.write_with_metadata(path, content, expected_version=None,
                                                metadata={"scope": target_scope})
