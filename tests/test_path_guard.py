from __future__ import annotations

import pytest

from agent_workbench.tools.workspace_tools import _resolve_inside


def test_resolve_inside_accepts_relative_and_nested(tmp_path):
    root = tmp_path / "root"
    (root / "sub").mkdir(parents=True)
    assert _resolve_inside(root, "sub/file.txt") == (root / "sub" / "file.txt").resolve()
    assert _resolve_inside(root, None) == root.resolve()


def test_resolve_inside_rejects_parent_escape(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    with pytest.raises(ValueError):
        _resolve_inside(root, "../outside.txt")


def test_resolve_inside_rejects_absolute_outside(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    with pytest.raises(ValueError):
        _resolve_inside(root, str(outside))


def test_resolve_inside_rejects_prefix_sibling(tmp_path):
    root = tmp_path / "root"
    sibling = tmp_path / "root2"
    root.mkdir()
    sibling.mkdir()
    with pytest.raises(ValueError):
        _resolve_inside(root, str(sibling / "x.txt"))
