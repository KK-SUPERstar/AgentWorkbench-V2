from __future__ import annotations

import pytest

from agent_workbench.tools.patch import PatchError, apply_unified_diff


def test_simple_replace():
    original = "def add(a, b):\n    return a - b\n"
    patch = """--- a/code.py
+++ b/code.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
"""
    result = apply_unified_diff(original, patch)
    assert result.text == "def add(a, b):\n    return a + b\n"
    assert (result.added, result.removed, result.hunks) == (1, 1, 1)


def test_multiple_hunks():
    original = "a\nb\nc\nd\ne\n"
    patch = """@@ -1,2 +1,2 @@
 a
-b
+B
@@ -4,2 +4,3 @@
 d
 e
+f
"""
    result = apply_unified_diff(original, patch)
    assert result.text == "a\nB\nc\nd\ne\nf\n"
    assert result.added == 2
    assert result.removed == 1


def test_context_mismatch_aborts():
    original = "a\nb\n"
    patch = """@@ -1,2 +1,2 @@
 a
-c
+C
"""
    with pytest.raises(PatchError):
        apply_unified_diff(original, patch)


def test_create_file_from_dev_null():
    patch = """--- /dev/null
+++ b/new.txt
@@ -0,0 +1,2 @@
+hello
+world
"""
    result = apply_unified_diff("", patch)
    assert result.text == "hello\nworld\n"


def test_no_newline_marker():
    original = "a\nb"
    patch = """@@ -1,2 +1,2 @@
 a
-b
+b
\\ No newline at end of file
"""
    result = apply_unified_diff(original, patch)
    assert result.text == "a\nb"


def test_hunk_count_mismatch():
    patch = """@@ -1,3 +1,3 @@
 a
"""
    with pytest.raises(PatchError):
        apply_unified_diff("a\n", patch)
