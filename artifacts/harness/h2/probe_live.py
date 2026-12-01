import json
from pathlib import Path

import httpx

cfg = json.loads(Path(r"C:\Users\admin\AppData\Local\AgentWorkbench\runtime\backend.json").read_text("utf-8"))
print("backend.json keys:", sorted(cfg.keys()))
PORT = cfg.get("port")
TOKEN = "rs3WBST-EhNmJdNdPiGkurU4LROVfD9mfhmEvyIXkJE"
BASE = f"http://127.0.0.1:{PORT}"
H = {"Authorization": f"Bearer {TOKEN}"}
client = httpx.Client(base_url=BASE, headers=H, timeout=30)

r = client.get("/harness/tools")
print("/harness/tools", r.status_code)
data = r.json()
print("counts:", json.dumps(data.get("counts"), ensure_ascii=False))
for item in data.get("items", []):
    print("  -", item["name"], "| exec=", item["executable"], "| cap=", item.get("capability"),
          "| perm=", item.get("permission"), "| src=", item.get("source"))
for src in data.get("sources", []):
    print("  src:", src["name"], src["kind"], "exec=", src["executable"], "|", src.get("note"))

r = client.get("/sessions")
payload = r.json()
sessions = payload["sessions"] if isinstance(payload, dict) else payload
print("\nsessions:", len(sessions))
for s in sessions[:5]:
    print("  ", s.get("id"), "|", s.get("name"), "| model=", s.get("model_config_id"),
          "| ws=", s.get("workspace_path"), "| perms=", s.get("permissions"))
