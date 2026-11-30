"""S7b2 UI acceptance: verify Markdown message rendering in the real desktop build.

Seeds a session with a Markdown assistant message (heading, list, fenced code,
quote, inline styles) into an isolated data root, launches the built release exe
with ``--page=0 --capture``, checks the rendered PNG, closes with WM_CLOSE and
verifies the backend was reaped.

Run: .venv/Scripts/python.exe scripts/acceptance_ui_s7b3_markdown.py
JSON: artifacts/migration/s7b3/markdown_result.json
"""

from __future__ import annotations

import asyncio
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

ARTIFACT = REPO_ROOT / "artifacts" / "migration" / "s7b3"
EXE = REPO_ROOT / "frontend" / "build" / "windows" / "x64" / "runner" / "Release" / "agent_workbench_ui.exe"

user32 = ctypes.windll.user32

MARKDOWN = """## 渲染验收

本段包含 **加粗**、*斜体* 与 `行内代码`，用于确认行内样式生效。

- 列表项一
- 列表项二

> 引用块：迁移到 Flutter 后仍需保留 Markdown 能力。

```python
def hello(name: str) -> str:
    return f"hi {name}"
```
"""


async def seed(root: Path) -> str:
    # The backend is launched with the base dir; ``config.data_dir()`` appends
    # ``/data`` itself, so the override must be the base dir, not ``<base>/data``.
    os.environ["AGENT_WORKBENCH_DATA_DIR"] = str(root)
    stale_db = root / "data" / "workbench.db"
    if stale_db.exists():
        stale_db.unlink()
    from agent_workbench.application.service import AppService
    from agent_workbench.domain.entities import ModelConfig

    service = AppService.create()
    model = service.save_model(ModelConfig("", "Acceptance", "openai", "", "local"))
    session = service.create_session(name="Markdown check", model_config_id=model.id)
    turn_id = "turn-md-1"
    service.repo.turns.create(
        turn_id=turn_id, session_id=session.id, trigger="user", status="completed",
    )
    service.repo.messages.add(
        message_id="m-md-user", session_id=session.id, turn_id=turn_id,
        role="user", kind="text", content="用 Markdown 回一段示例",
    )
    service.repo.messages.add(
        message_id="m-md-assistant", session_id=session.id, turn_id=turn_id,
        role="assistant", kind="text", content=MARKDOWN,
        metadata={"turn_id": turn_id},
    )
    await service.shutdown()
    return session.id


def _visible_windows(pid: int) -> list[int]:
    handles: list[int] = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def _callback(hwnd, _param):  # noqa: ANN001
        if not user32.IsWindowVisible(hwnd):
            return True
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid:
            handles.append(hwnd)
        return True

    user32.EnumWindows(_callback, 0)
    return handles


def main() -> int:
    ARTIFACT.mkdir(parents=True, exist_ok=True)
    out = ARTIFACT / "capture"
    root = ARTIFACT / "root"
    for name in ("data", "logs", "runtime", "workspace"):
        (root / name).mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    png = out / "page0.png"
    for stale in out.glob("*.png"):
        stale.unlink()

    result: dict[str, object] = {}
    if not EXE.exists():
        payload = {"ok": False, "detail": f"exe missing: {EXE}"}
        (ARTIFACT / "markdown_result.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(json.dumps(payload, ensure_ascii=False))
        return 1

    session_id = asyncio.run(seed(root))
    result["session_id"] = session_id

    env = dict(os.environ)
    env["AW_BASE_DIR"] = str(root)
    env["AW_REPO_ROOT"] = str(REPO_ROOT)
    env.pop("PYTHONPATH", None)
    ready = root / "runtime" / "ui_ready.json"
    backend = root / "runtime" / "backend.json"
    for path in (ready, backend):
        if path.exists():
            path.unlink()

    ui = subprocess.Popen(
        [str(EXE), "--page=0", f"--capture={out}"],
        cwd=str(EXE.parent),
        env=env,
    )
    try:
        deadline = time.time() + 140
        while time.time() < deadline:
            if png.exists() and png.stat().st_size > 0:
                break
            if ui.poll() is not None:
                break
            time.sleep(0.4)
        result["png"] = str(png)
        result["bytes"] = png.stat().st_size if png.exists() else 0
        result["ok"] = int(result["bytes"]) > 20000  # type: ignore[arg-type]

        windows = _visible_windows(ui.pid)
        result["window_found"] = bool(windows)
        if windows:
            user32.PostMessageW(windows[0], 0x0010, 0, 0)
        try:
            result["ui_exit_code"] = ui.wait(timeout=40)
        except subprocess.TimeoutExpired:
            ui.kill()
            result["ui_exit_code"] = -1
        time.sleep(1.2)
        result["backend_removed"] = not backend.exists()
    finally:
        if ui.poll() is None:
            ui.kill()

    ok = bool(result.get("ok")) and bool(result.get("backend_removed"))
    payload = {"ok": ok, "result": result}
    (ARTIFACT / "markdown_result.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(payload, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
