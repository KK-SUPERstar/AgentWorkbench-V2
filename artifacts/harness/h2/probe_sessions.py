import json
import sys
import time

import httpx

PORT = 22606
TOKEN = "rs3WBST-EhNmJdNdPiGkurU4LROVfD9mfhmEvyIXkJE"
client = httpx.Client(base_url=f"http://127.0.0.1:{PORT}",
                      headers={"Authorization": f"Bearer {TOKEN}"}, timeout=60)

items = client.get("/sessions").json()["items"]
print("sessions:", len(items))
for s in items[:6]:
    print(" ", s.get("id"), "|", s.get("name"), "| model=", s.get("model_config_id"),
          "| ws=", s.get("workspace_path"))
print()
print(json.dumps(items[0], ensure_ascii=False, indent=1)[:900] if items else "none")

models = client.get("/models").json()
models = models["items"] if isinstance(models, dict) else models
print("\nmodels:")
for m in models:
    print(" ", m.get("id"), "|", m.get("name"), "| provider=", m.get("provider"), "| enabled=", m.get("enabled"))
