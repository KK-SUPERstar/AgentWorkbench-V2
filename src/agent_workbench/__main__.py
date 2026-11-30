"""``python -m agent_workbench`` now starts the FastAPI backend.

The desktop client is the Flutter shell (``frontend/``). Before the S7 GUI
removal this module launched the PySide6 window; that code is gone, so the
module keeps the same command surface but serves the backend that the Flutter
shell (or any other client) talks to.
"""

from __future__ import annotations

from agent_workbench.api.server import main

if __name__ == "__main__":
    raise SystemExit(main())
