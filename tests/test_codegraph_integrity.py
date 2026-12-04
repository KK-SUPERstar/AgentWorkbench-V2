"""R1/R4：索引完整性单元测试（规格 §5.3/§8.3）。纯逻辑，不需要 CGC。"""
from __future__ import annotations

import pytest

from agent_workbench.codegraph.integrity import IntegrityError, verify_readback


def _manifest(entries):
    return {"entries": [{"relative_path": e, "sha256": "x"} for e in entries]}


def test_empty_workspace_is_explicit(tmp_path):
    report = verify_readback(
        manifest=_manifest([]), snapshot_root=tmp_path, facts={},
        expected_symbols=[], expected_calls=[],
    )
    assert report["verdict"] == "empty"


def test_missing_manifest_file_fails(tmp_path):
    (tmp_path / "app.py").write_text("def a(): pass\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="缺失"):
        verify_readback(
            manifest=_manifest(["app.py", "missing.py"]),
            snapshot_root=tmp_path,
            facts={"files": [{"relative_path": "app.py"}],
                   "functions": [{"name": "a", "path": str(tmp_path / "app.py")}],
                   "classes": [], "calls": []},
            expected_symbols=["a"], expected_calls=[],
        )


def test_missing_facts_fails(tmp_path):
    (tmp_path / "app.py").write_text("def a(): pass\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="File"):
        verify_readback(
            manifest=_manifest(["app.py"]), snapshot_root=tmp_path, facts={},
            expected_symbols=["a"], expected_calls=[],
        )


def test_missing_symbol_fails(tmp_path):
    (tmp_path / "app.py").write_text("def a(): pass\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="符号"):
        verify_readback(
            manifest=_manifest(["app.py"]), snapshot_root=tmp_path,
            facts={"files": [{"relative_path": "app.py"}],
                   "functions": [{"name": "other", "path": str(tmp_path / "app.py")}],
                   "classes": [], "calls": []},
            expected_symbols=["a"], expected_calls=[],
        )


def test_missing_call_edge_fails(tmp_path):
    (tmp_path / "app.py").write_text("def a(): pass\ndef b(): pass\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="调用边"):
        verify_readback(
            manifest=_manifest(["app.py"]), snapshot_root=tmp_path,
            facts={"files": [{"relative_path": "app.py"}],
                   "functions": [{"name": "a", "path": str(tmp_path / "app.py")},
                                {"name": "b", "path": str(tmp_path / "app.py")}],
                   "classes": [], "calls": []},
            expected_symbols=["a", "b"], expected_calls=[("a", "b")],
        )


def test_verified_facts_pass(tmp_path):
    (tmp_path / "app.py").write_text("def a():\n    b()\ndef b(): pass\n", encoding="utf-8")
    report = verify_readback(
        manifest=_manifest(["app.py"]), snapshot_root=tmp_path,
        facts={"files": [{"relative_path": "app.py"}],
               "functions": [{"name": "a", "path": str(tmp_path / "app.py")},
                            {"name": "b", "path": str(tmp_path / "app.py")}],
               "classes": [], "calls": [{"src": "a", "dst": "b"}]},
        expected_symbols=["a", "b"], expected_calls=[("a", "b")],
    )
    assert report["verdict"] == "verified"
    assert report["indexed_files"] == 1


def test_source_path_escape_fails(tmp_path):
    (tmp_path / "app.py").write_text("def a(): pass\n", encoding="utf-8")
    with pytest.raises(IntegrityError, match="越出快照"):
        verify_readback(
            manifest=_manifest(["app.py"]), snapshot_root=tmp_path,
            facts={"files": [{"relative_path": "app.py"}],
                   "functions": [{"name": "a",
                                  "path": str(tmp_path.parent / "evil.py")}],
                   "classes": [], "calls": []},
            expected_symbols=["a"], expected_calls=[],
        )