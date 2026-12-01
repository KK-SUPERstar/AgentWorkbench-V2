import os
import sqlite3

path = os.path.expandvars(r"%LOCALAPPDATA%\AgentWorkbench\data\workbench.db")
conn = sqlite3.connect(path)
tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
print("tables:", tables)
for name in ("model_configs", "models"):
    if name in tables:
        rows = list(conn.execute(f"SELECT * FROM {name}"))
        print(name, len(rows))
        for row in rows[:5]:
            print("  ", row)
if "secrets" in tables:
    print("secrets:", conn.execute("SELECT COUNT(*) FROM secrets").fetchone()[0])
if "sessions" in tables:
    print("sessions:", conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0])
