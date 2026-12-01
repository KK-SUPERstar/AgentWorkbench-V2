"""Convenience alias: ``python -m agent_workbench.server``."""

from __future__ import annotations

from agent_workbench.api.server import main

__all__ = ["main"]

if __name__ == "__main__":
    raise SystemExit(main())