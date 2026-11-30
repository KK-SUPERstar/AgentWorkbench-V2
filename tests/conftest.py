"""Shared pytest fixtures for the AgentWorkbench test suite.

The dev machine may run a system-wide HTTP proxy (Windows registry
``ProxyServer``); httpx/httpx2 honor it by default and would route local
test-server requests through the proxy, breaking loopback tests. Tests
that bind local HTTP servers must bypass proxies, so force ``NO_PROXY``
for the whole session here instead of relying on each test's environment.
"""
from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True)
def _bypass_proxy_for_loopback(monkeypatch):
    """Ensure loopback addresses never go through a configured proxy."""
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost,::1")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost,::1")
    yield
