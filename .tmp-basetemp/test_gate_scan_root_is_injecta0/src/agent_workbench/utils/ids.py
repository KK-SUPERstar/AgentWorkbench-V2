from __future__ import annotations

import secrets


def new_id(prefix: str = "") -> str:
    token = secrets.token_hex(8)
    return f"{prefix}_{token}" if prefix else token
