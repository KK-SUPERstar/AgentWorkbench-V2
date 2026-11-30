"""S7b acceptance: memory centre depth paths against the real backend.

Covers the items added in S7b that are pure data paths:
  * entry detail read (`GET /memory/entries/{id}`)
  * audit filtering (`GET /memory/audit?action=`)
  * hard delete (`DELETE /memory/entries/{id}?hard=true`)
  * MEMORY.md file read/write/delete (`/memory/files/{scope}`)
  * ensure space (`POST /memory/spaces`)

Run: .venv/Scripts/python.exe scripts/acceptance_memory_s7b.py
Exit code 0 when every check passes; JSON written to
artifacts/migration/s7b/memory_api.json.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib import error, request

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "artifacts" / "migration" / "s7b"
LOCAL = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local")))
TOKEN = "s7b-acceptance-token"


def call(base: str, path: str, method: str = "GET", body=None):
    payload = None if body is None else json.dumps(body).encode("utf-8")
    req = request.Request(base + path, data=payload, method=method)
    req.add_header("Authorization", f"Bearer {TOKEN}")
    req.add_header("Accept", "application/json")
    if payload is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, (json.loads(raw) if raw else None)
    except error.HTTPError as exc:
        raw = exc.read().decode("utf-8")
        return exc.code, (json.loads(raw) if raw else None)


def main() -> int:
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    work = ARTIFACT / "work"
    data_dir = work / "data"
    log_dir = work / "logs"
    data_dir.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    handshake = work / "backend.json"
    if handshake.exists():
        handshake.unlink()

    python = ROOT / ".venv" / "Scripts" / "python.exe"
    env = dict(os.environ)
    env["AW_BASE_DIR"] = str(data_dir)
    proc = subprocess.Popen(
        [
            str(python), "-m", "agent_workbench.api.server",
            "--host", "127.0.0.1", "--port", "0", "--token", TOKEN,
            "--handshake", str(handshake),
            "--log-dir", str(log_dir), "--data-dir", str(data_dir),
        ],
        cwd=str(ROOT), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )

    checks: dict[str, object] = {}
    diag: dict[str, object] = {}
    ok = False
    base = ""
    try:
        port = None
        for _ in range(200):
            if handshake.exists():
                try:
                    info = json.loads(handshake.read_text(encoding="utf-8"))
                    port = info.get("port")
                    break
                except Exception:
                    pass
            if proc.poll() is not None:
                break
            time.sleep(0.25)
        checks["handshake"] = port is not None
        if port is None:
            raise RuntimeError("backend handshake missing")
        base = f"http://127.0.0.1:{port}"

        status, health = call(base, "/system/health")
        checks["health"] = status == 200

        status, model = call(base, "/models", "POST", {
            "display_name": "S7b 模型",
            "provider": "openai-compatible",
            "base_url": "http://127.0.0.1:9/v1",
            "model_id": "s7b-model",
        })
        diag["model"] = {"status": status, "body": model}
        model_id = model.get("id") if isinstance(model, dict) else None
        checks["model_created"] = status in (200, 201) and bool(model_id)

        status, created = call(base, "/sessions", "POST", {
            "name": f"S7b 记忆会话 {uuid.uuid4().hex[:6]}",
            "model_config_id": model_id,
        })
        diag["session"] = {"status": status, "body": created}
        session = None
        if isinstance(created, dict):
            session = created.get("id") or (created.get("session") or {}).get("id")
        checks["session_created"] = status in (200, 201) and bool(session)

        status, project = call(base, "/memory/spaces", "POST", {"kind": "project"})
        project_id = (project or {}).get("id") if isinstance(project, dict) else None
        checks["project_space"] = status in (200, 201) and bool(project_id)

        grant_status, grant_body = call(base, "/memory/grants", "POST", {
            "session_id": session,
            "space_id": project_id,
            "permission": "write",
            "mode": "persistent",
        })
        checks["grant_created"] = grant_status in (200, 201)
        diag["grant"] = {"status": grant_status, "body": grant_body}

        title = f"S7b 条目 {uuid.uuid4().hex[:6]}"
        status, entry = call(base, "/memory/entries", "POST", {
            "space_id": project_id,
            "title": title,
            "content": "S7b 记忆条目内容：用于详情读取与硬删除验证。",
            "kind": "note",
            "contributed_session_id": session,
        })
        diag["entry"] = {"status": status, "body": entry}
        entry_id = (entry or {}).get("id") if isinstance(entry, dict) else None
        checks["entry_upserted"] = status in (200, 201) and bool(entry_id)

        status, detail = call(base, f"/memory/entries/{entry_id}")
        checks["entry_detail"] = (
            status == 200
            and isinstance(detail, dict)
            and detail.get("title") == title
            and "S7b 记忆条目内容" in (detail.get("content") or "")
        )

        status, audit = call(base, "/memory/audit?action=write&limit=200")
        rows = (audit or {}).get("items", []) if isinstance(audit, dict) else []
        checks["audit_filter"] = (
            status == 200
            and bool(rows)
            and all(row.get("action") == "write" for row in rows)
        )

        status, scopes = call(base, "/memory/scopes")
        scope_items = (scopes or {}).get("items", []) if isinstance(scopes, dict) else []
        diag["scopes"] = scope_items
        scope = scope_items[0]["scope"] if scope_items else f"project-{project_id}"
        status, written = call(base, f"/memory/files/{scope}", "PUT", {
            "content": "# S7b 记忆\n- 写入验证",
            "name": "MEMORY.md",
        })
        checks["memory_file_write"] = status in (200, 201)

        status, read_back = call(base, f"/memory/files/{scope}?name=MEMORY.md")
        diag["read_back"] = {"status": status, "body": read_back}
        content_value = read_back.get("content") if isinstance(read_back, dict) else None
        if isinstance(content_value, dict):
            content_value = content_value.get("content")
        checks["memory_file_read"] = (
            status == 200
            and isinstance(content_value, str)
            and "写入验证" in content_value
        )

        status, _ = call(base, f"/memory/files/{scope}?name=MEMORY.md", "DELETE")
        checks["memory_file_delete"] = status in (200, 204)
        status, after_delete = call(base, f"/memory/files/{scope}?name=MEMORY.md")
        checks["memory_file_gone"] = status == 200 and not (after_delete or {}).get("content")

        status, _ = call(base, f"/memory/entries/{entry_id}?hard=true", "DELETE")
        checks["entry_hard_delete"] = status in (200, 204)
        status, listing = call(base, f"/memory/entries?space_id={project_id}&include_deleted=true&limit=200")
        items = (listing or {}).get("items", []) if isinstance(listing, dict) else []
        checks["entry_gone"] = status == 200 and all(item.get("id") != entry_id for item in items)

        ok = all(bool(value) for value in checks.values())
    except Exception as exc:  # noqa: BLE001 - acceptance must report, not crash
        checks["exception"] = f"{exc}"
    finally:
        try:
            if base:
                call(base, "/system/shutdown", "POST")
        except Exception:
            pass
        try:
            proc.wait(timeout=20)
        except Exception:
            proc.terminate()

    result = {"ok": ok, "checks": checks}
    (ARTIFACT / "memory_api.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (ARTIFACT / "memory_api_diag.json").write_text(
        json.dumps(diag, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())