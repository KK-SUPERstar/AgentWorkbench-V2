"""Secret redaction shared by the error card, logs and persistence layer.

Rules only replace the credential fragment; structure, key names, HTTP status
codes and provider error codes are preserved. Redaction is idempotent: running
it again on text that already contains ``[REDACTED]`` leaves the text unchanged.
"""

from __future__ import annotations

import copy
import re
from typing import Any

_REDACTED = "[REDACTED]"

# --- Authorization header: ``Authorization: Bearer|Basic|Token <cred>``.
# Group 1 = scheme label up to the credential, group 2 = credential.
_AUTH_HEADER_PATTERN = re.compile(
    r"(?i)(authorization\s*:\s*(?:bearer|basic|token)\s+)([^\s;]+)"
)

# --- Cookie / Set-Cookie: redact the whole cookie value run.
_COOKIE_PATTERN = re.compile(
    r"(?i)(set-cookie\s*:\s*|cookie\s*:\s*)([^\r\n]*)"
)

# --- Bare scheme token: ``Bearer <cred>`` outside a header context.
_BARE_BEARER_PATTERN = re.compile(
    r"(?i)\bbearer\s+([A-Za-z0-9_\-./+=]{8,})"
)

# --- Credentials embedded in a URL: ``scheme://user:pass@host``.
_URL_CRED_PATTERN = re.compile(
    r"([a-zA-Z][a-zA-Z0-9+.\-]*://)[^/@\s:]+:[^/@\s]+@"
)

# --- Key/value forms (JSON and query string): keep key + separator, redact value.
# Group 1 = secret key, group 2 = separator/quote run, group 3 = credential value.
_KEYVAL_PATTERN = re.compile(
    r"(?i)(password|passwd|pwd|secret|token|api[_-]?key|apikey)"
    r"(\"?\s*[:=]\s*\"?)([^\s&\"',;}]+)"
)

# Dict keys that name a secret: when traversing a structured payload the key
# itself tells us the value is sensitive, so the value is redacted even if the
# bare string carries no marker.
_SECRET_KEYS = {
    "password", "passwd", "pwd", "secret", "token",
    "api_key", "apikey", "authorization", "bearer",
    "api_secret", "client_secret", "refresh_token", "access_token",
}

_COOKIE_SEGMENT_PATTERN = re.compile(r"([^=;\s]+)=([^;]*)")


def _redact_cookie_value(prefix: str, remainder: str) -> str:
    def _segment(m: re.Match[str]) -> str:
        return f"{m.group(1)}={_REDACTED}"

    return prefix + _COOKIE_SEGMENT_PATTERN.sub(_segment, remainder)

# --- Direct provider / vendor key prefixes.
_DIRECT_TOKEN_PATTERNS = [
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"\bark-[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bASIA[0-9A-Z]{16}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
]


def redact(text: str | None) -> str | None:
    """Redact credential fragments in ``text``; return ``None`` for ``None``."""
    if text is None:
        return None
    if not isinstance(text, str):
        return text
    out = text

    # Header / cookie forms first so the scheme label is not mistaken for a
    # key/value secret.
    out = _AUTH_HEADER_PATTERN.sub(lambda m: f"{m.group(1)}{_REDACTED}", out)
    out = _COOKIE_PATTERN.sub(
        lambda m: _redact_cookie_value(m.group(1), m.group(2)), out
    )
    out = _BARE_BEARER_PATTERN.sub(f"Bearer {_REDACTED}", out)
    out = _URL_CRED_PATTERN.sub(rf"\g<1>{_REDACTED}@", out)

    # Key/value: preserve the key name and separator, redact only the value.
    out = _KEYVAL_PATTERN.sub(lambda m: f"{m.group(1)}{m.group(2)}{_REDACTED}", out)

    # Direct vendor key prefixes.
    for pattern in _DIRECT_TOKEN_PATTERNS:
        out = pattern.sub(_REDACTED, out)

    return out


def redact_obj(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            if str(k).strip().lower() in _SECRET_KEYS:
                out[k] = _REDACTED if not isinstance(v, (dict, list)) else redact_obj(v)
            else:
                out[k] = redact_obj(v)
        return out
    if isinstance(value, list):
        return [redact_obj(v) for v in value]
    return value


def redact_error_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Deep-copy an error payload and run every string through :func:`redact`.

    Used as a last-line guard before UI display or log writing. The original
    dict is never mutated.
    """
    if not isinstance(payload, dict):
        return redact_obj(payload)
    return redact_obj(copy.deepcopy(payload))
