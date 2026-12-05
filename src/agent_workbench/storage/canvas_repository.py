"""画布 SQLite 仓储（规格 §7）：文档/视图/操作幂等/代次，全部参数化事务。"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agent_workbench.domain.entities import utc_now
from agent_workbench.storage.database import Database
from agent_workbench.storage.repositories import Repository
from agent_workbench.utils.ids import new_id


_COLUMN_MAP = {"graph": "graph_json"}


class CanvasRepository:
    def __init__(self, db: Database):
        self.db = db

    # ---- workspace / generation -------------------------------------------

    def upsert_workspace(self, workspace_id: str, canonical_root: str) -> None:
        now = utc_now()
        if self.db.execute_count(
            "UPDATE codegraph_workspaces SET canonical_root=?, updated_at=? "
            "WHERE workspace_id=?",
            (canonical_root, now, workspace_id),
        ):
            return
        try:
            self.db.run_transaction(
                lambda conn: conn.execute(
                    """
                    INSERT INTO codegraph_workspaces(workspace_id, canonical_root, created_at, updated_at)
                    VALUES (?,?,?,?)
                    """,
                    (workspace_id, canonical_root, now, now),
                )
            )
        except Exception:  # noqa: BLE001 - canonical_root 唯一冲突 = 已存在
            self.db.execute(
                "UPDATE codegraph_workspaces SET updated_at=? WHERE workspace_id=?",
                (now, workspace_id),
            )

    def get_workspace(self, workspace_id: str) -> dict[str, Any] | None:
        row = self.db.query_one(
            "SELECT * FROM codegraph_workspaces WHERE workspace_id=?", (workspace_id,)
        )
        return dict(row) if row else None

    def set_active_generation(self, workspace_id: str, generation_id: str | None) -> None:
        self.db.run_transaction(
            lambda conn: conn.execute(
                "UPDATE codegraph_workspaces SET active_generation_id=?, updated_at=? "
                "WHERE workspace_id=?",
                (generation_id, utc_now(), workspace_id),
            )
        )

    def publish_generation(self, workspace_id: str, generation_id: str, job_id: str) -> bool:
        """R4：原子发布（规格 §8.3）——同一事务内 job=ready、generation=ready、
        active_generation=new。任一失败整体回滚，不发 ready。"""
        now = utc_now()

        def _tx(conn):
            cur = conn.execute(
                "UPDATE codegraph_generations SET state='ready', completed_at=? WHERE id=?",
                (now, generation_id),
            )
            if cur.rowcount != 1:
                raise RuntimeError("generation 不存在")
            cur = conn.execute(
                "UPDATE codegraph_workspaces SET active_generation_id=?, updated_at=? "
                "WHERE workspace_id=?",
                (generation_id, now, workspace_id),
            )
            if cur.rowcount != 1:
                raise RuntimeError("workspace 不存在")
            cur = conn.execute(
                "UPDATE codegraph_jobs SET state='ready', updated_at=? WHERE id=?",
                (now, job_id),
            )
            if cur.rowcount != 1:
                raise RuntimeError("job 不存在")
            return True
        return self.db.run_transaction(_tx)

    def list_unfinished_jobs(self, workspace_id: str | None = None) -> list[dict[str, Any]]:
        """R4 重启恢复：扫描非终态作业（queued/snapshotting/indexing/validating）。"""
        if workspace_id:
            rows = self.db.query(
                "SELECT * FROM codegraph_jobs WHERE workspace_id=? AND state IN "
                "('queued','snapshotting','indexing','validating')",
                (workspace_id,),
            )
        else:
            rows = self.db.query(
                "SELECT * FROM codegraph_jobs WHERE state IN "
                "('queued','snapshotting','indexing','validating')",
            )
        return [dict(row) for row in rows]

    def mark_job_interrupted(self, job_id: str) -> None:
        self.db.run_transaction(
            lambda conn: conn.execute(
                "UPDATE codegraph_jobs SET state='interrupted', updated_at=? WHERE id=?",
                (utc_now(), job_id),
            )
        )

    def create_generation(self, workspace_id: str, manifest_hash: str,
                          provider_version: str, backend: str, relative_store_path: str,
                          git_head: str | None = None) -> str:
        generation_id = new_id("gen")
        now = utc_now()
        self.db.run_transaction(
            lambda conn: conn.execute(
                """
                INSERT INTO codegraph_generations(
                    id, workspace_id, manifest_hash, state, provider_version,
                    backend, relative_store_path, git_head, stats_json, created_at
                ) VALUES (?,?,?,?,?,?,?,?,'{}',?)
                """,
                (generation_id, workspace_id, manifest_hash, "building",
                 provider_version, backend, relative_store_path, git_head, now),
            )
        )
        return generation_id

    def finish_generation(self, generation_id: str, state: str,
                          stats: dict[str, Any] | None = None) -> None:
        self.db.run_transaction(
            lambda conn: conn.execute(
                "UPDATE codegraph_generations SET state=?, stats_json=?, completed_at=? "
                "WHERE id=?",
                (state, json.dumps(stats or {}, ensure_ascii=False), utc_now(), generation_id),
            )
        )

    def active_generation(self, workspace_id: str) -> dict[str, Any] | None:
        ws = self.get_workspace(workspace_id)
        if not ws or not ws.get("active_generation_id"):
            return None
        row = self.db.query_one(
            "SELECT * FROM codegraph_generations WHERE id=?", (ws["active_generation_id"],)
        )
        return dict(row) if row else None

    # ---- jobs --------------------------------------------------------------

    def create_job(self, workspace_id: str, generation_id: str, owner_conversation_id: str,
                   provider_job_id: str | None = None) -> str:
        job_id = new_id("cgj")
        now = utc_now()
        self.db.run_transaction(
            lambda conn: conn.execute(
                """
                INSERT INTO codegraph_jobs(
                    id, workspace_id, generation_id, owner_conversation_id,
                    provider_job_id, state, created_at, updated_at
                ) VALUES (?,?,?,?,?,'queued',?,?)
                """,
                (job_id, workspace_id, generation_id, owner_conversation_id,
                 provider_job_id, now, now),
            )
        )
        return job_id

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM codegraph_jobs WHERE id=?", (job_id,))
        return dict(row) if row else None

    def update_job(self, job_id: str, state: str, **extra: Any) -> None:
        cols = ["state=?"]
        params: list[Any] = [state]
        if "progress" in extra:
            cols.append("progress_json=?")
            params.append(json.dumps(extra["progress"], ensure_ascii=False))
        if "error" in extra:
            cols.append("error_json=?")
            params.append(json.dumps(extra["error"], ensure_ascii=False))
        if "provider_job_id" in extra:
            cols.append("provider_job_id=?")
            params.append(extra["provider_job_id"])
        cols.append("updated_at=?")
        params.append(utc_now())
        params.append(job_id)
        self.db.run_transaction(
            lambda conn: conn.execute(
                f"UPDATE codegraph_jobs SET {', '.join(cols)} WHERE id=?", tuple(params)
            )
        )

    # ---- documents ---------------------------------------------------------

    def create_document(self, conversation_id: str, workspace_id: str, kind: str,
                        title: str, generation_id: str | None = None,
                        pending_job_id: str | None = None) -> dict[str, Any]:
        doc_id = new_id("cv")
        now = utc_now()
        self.db.run_transaction(
            lambda conn: conn.execute(
                """
                INSERT INTO canvas_documents(
                    id, conversation_id, workspace_id, generation_id, kind, title,
                    status, revision, schema_version, pending_job_id, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,'loading',1,1,?,?,?)
                """,
                (doc_id, conversation_id, workspace_id, generation_id, kind,
                 title, pending_job_id, now, now),
            )
        )
        self.db.run_transaction(
            lambda conn: conn.execute(
                "INSERT INTO canvas_views(canvas_id, view_revision, state_json, updated_at) "
                "VALUES (?,1,'{}',?)",
                (doc_id, now),
            )
        )
        return self.get_document(doc_id) or {}

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM canvas_documents WHERE id=?", (doc_id,))
        if not row:
            return None
        doc = dict(row)
        doc["graph"] = json.loads(doc.pop("graph_json") or "null") if doc.get("graph_json") else None
        view = self.db.query_one(
            "SELECT * FROM canvas_views WHERE canvas_id=?", (doc_id,)
        )
        doc["view"] = dict(view) if view else None
        return doc

    def list_documents(self, conversation_id: str, workspace_id: str,
                       limit: int = 50) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT id, kind, title, status, revision, generation_id, updated_at "
            "FROM canvas_documents WHERE conversation_id=? AND workspace_id=? "
            "ORDER BY updated_at DESC LIMIT ?",
            (conversation_id, workspace_id, max(1, min(100, int(limit)))),
        )
        return [dict(row) for row in rows]

    def update_document(self, doc_id: str, *, status: str | None = None,
                        revision: int | None = None, graph: Any = None,
                        generation_id: str | None = None,
                        pending_job_id: str | None = None) -> None:
        sets = []
        params: list[Any] = []
        if status is not None:
            sets.append("status=?")
            params.append(status)
        if revision is not None:
            sets.append("revision=?")
            params.append(revision)
        if graph is not None:
            sets.append("graph_json=?")
            params.append(json.dumps(graph, ensure_ascii=False))
        if generation_id is not None:
            sets.append("generation_id=?")
            params.append(generation_id)
        if pending_job_id is not None:
            sets.append("pending_job_id=?")
            params.append(pending_job_id)
        if not sets:
            return
        sets.append("updated_at=?")
        params.append(utc_now())
        params.append(doc_id)
        self.db.run_transaction(
            lambda conn: conn.execute(
                f"UPDATE canvas_documents SET {', '.join(sets)} WHERE id=?", tuple(params)
            )
        )

    def cas_document(self, doc_id: str, expected_revision: int, **fields: Any) -> bool:
        """CAS 更新文档（规格 §7：WHERE revision=expected）。"""
        return self._cas("canvas_documents", doc_id, expected_revision, fields)

    def cas_view(self, doc_id: str, expected_view_revision: int, state: dict[str, Any]) -> bool:
        return self._cas(
            "canvas_views", doc_id, expected_view_revision,
            {"state_json": json.dumps(state, ensure_ascii=False),
             "view_revision": expected_view_revision + 1},
        )

    def _cas(self, table: str, doc_id: str, expected: int, fields: dict[str, Any]) -> bool:
        sets = []
        params: list[Any] = []
        for key, value in fields.items():
            if value is None:
                continue
            col = "view_revision" if table == "canvas_views" else _COLUMN_MAP.get(key, key)
            sets.append(f"{col}=?")
            params.append(value)
        if not sets:
            return True
        sets.append("updated_at=?")
        params.append(utc_now())
        pk_col = "canvas_id" if table == "canvas_views" else "id"
        params.append(doc_id)
        params.append(expected)
        def _run(conn) -> bool:
            cur = conn.execute(
                f"UPDATE {table} SET {', '.join(sets)} WHERE {pk_col}=? AND "
                + ("view_revision=?" if table == "canvas_views" else "revision=?"),
                tuple(params),
            )
            return cur.rowcount == 1
        return self.db.run_transaction(_run)

    def save_revision(self, doc_id: str, revision: int, graph: Any) -> None:
        self.db.run_transaction(
            lambda conn: conn.execute(
                "INSERT INTO canvas_revisions(canvas_id, revision, graph_json, created_at) "
                "VALUES (?,?,?,?)",
                (doc_id, revision, json.dumps(graph, ensure_ascii=False), utc_now()),
            )
        )

    def last_revision_graph(self, doc_id: str) -> Any:
        row = self.db.query_one(
            "SELECT graph_json FROM canvas_revisions WHERE canvas_id=? "
            "ORDER BY revision DESC LIMIT 1",
            (doc_id,),
        )
        return json.loads(row["graph_json"]) if row else None

    def revision_graph(self, doc_id: str, revision: int) -> Any:
        row = self.db.query_one(
            "SELECT graph_json FROM canvas_revisions WHERE canvas_id=? AND revision=?",
            (doc_id, revision),
        )
        return json.loads(row["graph_json"]) if row else None

    # ---- operations idempotency -------------------------------------------

    def remember_operation(self, conversation_id: str, request_id: str,
                           request_hash: str, response: Any) -> bool:
        now = utc_now()
        try:
            self.db.run_transaction(
                lambda conn: conn.execute(
                    """
                    INSERT INTO canvas_operations(
                        conversation_id, request_id, request_hash, response_json, created_at
                    ) VALUES (?,?,?,?,?)
                    """,
                    (conversation_id, request_id, request_hash,
                     json.dumps(response, ensure_ascii=False), now),
                )
            )
            return True
        except Exception:  # noqa: BLE001 - 唯一键冲突 = 已执行过
            return False

    def pending_documents_for_job(self, job_id: str) -> list[dict[str, Any]]:
        """R4：绑定该 job 且仍在 loading 的文档（投影目标）。"""
        rows = self.db.query(
            "SELECT id FROM canvas_documents WHERE pending_job_id=? AND status='loading'",
            (job_id,),
        )
        return [dict(row) for row in rows]

    def latest_job(self, workspace_id: str) -> dict[str, Any] | None:
        """该 workspace 最近一个作业（任意状态；P0-03 canvas_open 绑定进行中作业）。"""
        row = self.db.query_one(
            "SELECT * FROM codegraph_jobs WHERE workspace_id=? "
            "ORDER BY created_at DESC LIMIT 1",
            (workspace_id,),
        )
        return dict(row) if row else None

    def latest_ready_job(self, workspace_id: str) -> dict[str, Any] | None:
        """该 workspace 最近一个 ready 作业（AI 工具路径默认绑定）。"""
        row = self.db.query_one(
            "SELECT * FROM codegraph_jobs WHERE workspace_id=? AND state='ready' "
            "ORDER BY updated_at DESC LIMIT 1",
            (workspace_id,),
        )
        return dict(row) if row else None

    def prior_operation(self, conversation_id: str, request_id: str,
                        request_hash: str) -> Any:
        row = self.db.query_one(
            "SELECT response_json FROM canvas_operations "
            "WHERE conversation_id=? AND request_id=? AND request_hash=?",
            (conversation_id, request_id, request_hash),
        )
        return json.loads(row["response_json"]) if row else None

    def delete_document(self, doc_id: str) -> None:
        self.db.run_transaction(
            lambda conn: conn.execute(
                "DELETE FROM canvas_documents WHERE id=?", (doc_id,)
            )
        )


def attach(repo: Repository) -> CanvasRepository:
    """把画布仓储挂到现有 Repository 门面（不改动 Repository 本体）。"""
    repo.canvas = CanvasRepository(repo.db)  # type: ignore[attr-defined]
    return repo
