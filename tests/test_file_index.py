from __future__ import annotations

from pathlib import Path

from agent_workbench.tools.file_index import FileIndex, extract_symbols


def _workspace(tmp_path: Path) -> Path:
    root = tmp_path / "ws"
    (root / "src").mkdir(parents=True)
    (root / "docs").mkdir(parents=True)
    (root / "node_modules").mkdir(parents=True)
    (root / "assets").mkdir(parents=True)
    (root / "src" / "app.py").write_text(
        "import os\n"
        "\n"
        "def parse_config(path):\n"
        "    data = \"\"\n"
        "    for line in path:\n"
        "        data += line\n"
        "    return data\n"
        "\n"
        "\n"
        "class Loader:\n"
        "    def load(self):\n"
        "        return parse_config([])\n",
        encoding="utf-8",
    )
    (root / "docs" / "guide.md").write_text(
        "parse_config is documented here. 中文说明段落。\n", encoding="utf-8"
    )
    (root / "node_modules" / "dep.js").write_text(
        "function parse_config() { return 1 }\n", encoding="utf-8"
    )
    (root / "assets" / "blob.bin").write_bytes(b"\x00\x01\x02binary")
    (root / "src" / "huge.txt").write_text("x" * 5000, encoding="utf-8")
    return root


def _index(tmp_path: Path, root: Path) -> FileIndex:
    return FileIndex(
        tmp_path / "index" / "index.db", root,
        max_file_bytes=2000, refresh_seconds=0.0,
    )


def test_update_indexes_text_files_and_skips_noise(tmp_path):
    root = _workspace(tmp_path)
    index = _index(tmp_path, root)
    result = index.update(force=True)

    assert result.total_files == 2
    assert result.indexed == 2
    status = index.status()
    assert status["files"] == 2
    assert status["parser"] == "regex"
    assert status["symbols"] >= 3
    assert "python" in status["languages"]


def test_python_symbols_have_correct_ranges(tmp_path):
    root = _workspace(tmp_path)
    index = _index(tmp_path, root)
    index.update(force=True)

    match = index.symbols(name="parse_config")
    assert match
    symbol = match[0]
    assert symbol["kind"] == "function"
    assert symbol["line"] == 3
    assert symbol["end_line"] == 7

    cls = index.symbols(name="Loader")[0]
    assert cls["kind"] == "class"
    assert cls["line"] == 10


def test_search_returns_path_and_snippet(tmp_path):
    root = _workspace(tmp_path)
    index = _index(tmp_path, root)
    index.update(force=True)

    results = index.search("parse_config", limit=10)
    paths = [item["path"] for item in results]
    assert "src/app.py" in paths
    assert all("<<>>" not in item["snippet"] for item in results)
    assert any("<<" in item["snippet"] for item in results)


def test_search_falls_back_for_chinese_and_odd_input(tmp_path):
    root = _workspace(tmp_path)
    index = _index(tmp_path, root)
    index.update(force=True)

    assert index.search("中文", limit=5)
    assert index.search("def (", limit=5) is not None
    assert index.search("   ", limit=5) == []


def test_read_symbol_returns_body_and_tracks_repeats(tmp_path):
    root = _workspace(tmp_path)
    index = _index(tmp_path, root)
    index.update(force=True)

    found = index.read_symbol("parse_config", path="src/app.py")
    assert found is not None
    assert found["text"].startswith("def parse_config")
    assert "return data" in found["text"]

    sha = index.file_sha256("src/app.py")
    first = index.note_read("s1", "src/app.py", sha, found["line"], found["end_line"])
    second = index.note_read("s1", "src/app.py", sha, found["line"], found["end_line"])
    assert first["repeat"] is False
    assert second["repeat"] is True and second["previous_reads"] == 1


def test_incremental_update_only_touches_changed_files(tmp_path):
    root = _workspace(tmp_path)
    index = _index(tmp_path, root)
    index.update(force=True)

    with (root / "src" / "app.py").open("a", encoding="utf-8") as handle:
        handle.write("\n\ndef extra_helper():\n    return 42\n")

    result = index.update(force=True)
    assert result.updated == 1
    assert result.indexed == 0
    assert result.unchanged == 1
    assert index.symbols(name="extra_helper")

    (root / "docs" / "guide.md").unlink()
    removed = index.update(force=True)
    assert removed.removed == 1
    assert removed.total_files == 1


def test_reset_clears_every_table(tmp_path):
    root = _workspace(tmp_path)
    index = _index(tmp_path, root)
    index.update(force=True)
    index.reset()
    status = index.status()
    assert status["files"] == 0 and status["symbols"] == 0


def test_regex_extractor_handles_js_and_unknown_languages():
    js = extract_symbols("export function boot() {\n  return 1;\n}\n", "javascript")
    assert js and js[0]["name"] == "boot" and js[0]["kind"] == "function"

    assert extract_symbols("plain text", "text") == []
