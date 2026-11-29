from __future__ import annotations

import sys

import pytest

from agent_workbench.security import dpapi


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")
def test_dpapi_roundtrip():
    secret = b"sk-test-1234567890"
    blob = dpapi.protect(secret)
    assert blob != secret
    assert dpapi.unprotect(blob) == secret


@pytest.mark.skipif(sys.platform != "win32", reason="DPAPI is Windows-only")
def test_dpapi_rejects_wrong_entropy():
    blob = dpapi.protect(b"secret", entropy=b"a")
    with pytest.raises(OSError):
        dpapi.unprotect(blob, entropy=b"b")
