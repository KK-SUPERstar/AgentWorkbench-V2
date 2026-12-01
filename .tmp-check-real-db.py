import sqlite3
from pathlib import Path

db = Path.home() / "AppData" / "Local" / "AgentWorkbench" / "workbench.db"
print("db:", db, db.exists())
if db.exists():
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    print("models:")
    for r in con.execute("SELECT id, display_name, provider, base_url, model_id, enabled FROM model_configs"):
        d = dict(r)
        # never print secrets; model_configs has no key column here
        print(" ", d)
    print("agents:")
    for r in con.execute("SELECT id, name, role, adapter_type, model_config_id, enabled, archived FROM agents ORDER BY created_at DESC LIMIT 10"):
        print(" ", dict(r))
    con.close()
