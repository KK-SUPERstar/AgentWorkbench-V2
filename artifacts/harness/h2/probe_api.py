import json
import sys

import httpx

BASE = "http://127.0.0.1:22606"


def show(path):
    try:
        r = httpx.get(BASE + path, timeout=10)
        body = r.text
        if len(body) > 1200:
            body = body[:1200] + "...<truncated>"
        print(f"GET {path} -> {r.status_code}\n{body}\n")
    except Exception as exc:  # noqa: BLE001
        print(f"GET {path} -> ERR {exc}\n")


for p in ["/health", "/api/health", "/harness/tools", "/api/harness/tools"]:
    show(p)
