"""Code index for the Agent's file tools.

The index is derived state and never lives inside the user's project. It is a
separate SQLite database under the application data directory, keyed by the
workspace path, so deleting it only costs a rebuild.

What it provides:

* incremental full-text search (FTS5 when available, LIKE fallback otherwise);
* symbol extraction with a regex parser (``parser="regex"`` is reported as a
  capability limitation, never presented as a real AST/LSP);
* a per-session read ledger so a repeated read can be answered with
  "you already read this range" instead of paying for the same bytes again.
"""

from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from agent_workbench.config import (
    DEFAULT_INDEX_MAX_FILE_BYTES,
    DEFAULT_INDEX_MAX_FILES,
    DEFAULT_INDEX_MAX_READ_ROWS,
    DEFAULT_INDEX_REFRESH_SECONDS,
    index_dir,
)

SKIP_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv",
    "env", "dist", "build", "target", "out", ".dart_tool", ".idea", ".gradle",
    ".next", ".nuxt", ".tox", ".mypy_cache", ".pytest_cache", ".ruff_cache",
    "coverage", "htmlcov", ".flutter-plugins", ".pub-cache",
}

LANG_BY_EXT: dict[str, str] = {
    ".py": "python", ".pyi": "python",
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".jsx": "javascript",
    ".go": "go", ".rs": "rust", ".java": "java", ".kt": "kotlin",
    ".cs": "csharp", ".c": "c", ".h": "c", ".cc": "cpp", ".cpp": "cpp",
    ".hpp": "cpp", ".swift": "swift", ".rb": "ruby", ".php": "php",
    ".dart": "dart", ".scala": "scala", ".lua": "lua",
}

TEXT_EXTS: set[str] = set(LANG_BY_EXT) | {
    ".md", ".txt", ".rst", ".json", ".jsonl", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".conf", ".html", ".htm", ".css", ".scss", ".sql",
    ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".env", ".gradle",
    ".dockerfile", ".gitignore", ".editorconfig",
}

_BRACE_LANGS = {"javascript", "typescript", "go", "rust", "java", "kotlin", "csharp", "c", "cpp", "swift", "php", "dart", "scala"}

_PY_DEF = re.compile(r"^(?P<indent>[ \t]*)(?:async[ \t]+)?(?:def|class)[ \t]+(?P<name>[A-Za-z_]\w*)")
_JS_DEF = re.compile(
    r"^(?P<indent>[ \t]*)(?:export[ \t]+)?(?:default[ \t]+)?"
    r"(?:async[ \t]+)?(?:function\*?[ \t]+(?P<fn>[A-Za-z_$][\w$]*)"
    r"|class[ \t]+(?P<cls>[A-Za-z_$][\w$]*)"
    r"|(?:const|let|var)[ \t]+(?P<var>[A-Za-z_$][\w$]*)[ \t]*=[ \t]*(?:async[ \t]*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)[ \t]*=>)"
)
_GO_DEF = re.compile(r"^(?:func[ \t]+(?:\([^)]*\)[ \t]*)?(?P<name>[A-Za-z_]\w*)|type[ \t]+(?P<type>[A-Za-z_]\w*)[ \t]+struct)")
_RUST_DEF = re.compile(r"^[ \t]*(?:pub(?:\([^)]*\))?[ \t]+)?(?:async[ \t]+)?(?:fn[ \t]+(?P<fn>[A-Za-z_]\w*)|(?:struct|enum|trait)[ \t]+(?P<type>[A-Za-z_]\w*))")
_JAVA_DEF = re.compile(
    r"^[ \t]*(?:public|private|protected|internal|static|final|abstract|async|sealed|open|data|partial|[ \t])*"
    r"(?:class|interface|enum|record)[ \t]+(?P<cls>[A-Za-z_]\w*)"
    r"|^[ \t]*(?:public|private|protected|internal|static|final|abstract|[ \t])*[A-Za-z_<>\[\],.? ]+[ \t]+(?P<fn>[A-Za-z_]\w*)[ \t]*\("
)


@dataclass
class IndexUpdate:
    indexed: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0
    skipped: int = 0
    total_files: int = 0
    duration_ms: int = 0
    throttled: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "indexed": self.indexed, "updated": self.updated,
            "unchanged": self.unchanged, "removed": self.removed,
            "skipped": self.skipped, "total_files": self.total_files,
            "duration_ms": self.duration_ms, "throttled": self.throttled,
        }


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _lang_for(path: Path) -> str:
    name = path.name.lower()
    if name in {"dockerfile", "makefile"}:
        return name
    return LANG_BY_EXT.get(path.suffix.lower(), "")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_probably_text(data: bytes) -> bool:
    if b"\x00" in data[:4096]:
        return False
    try:
        decoded = data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    if not decoded:
        return True
    bad = decoded.count("\ufffd")
    return bad / max(1, len(decoded)) < 0.02


def _indent_width(line: str) -> int:
    expanded = line.expandtabs(4)
    return len(expanded) - len(expanded.lstrip(" "))


def _python_end(lines: list[str], start_index: int, base_indent: int) -> int:
    """Return 1-based end line of a Python block starting at start_index."""
    end = start_index + 1
    for index in range(start_index + 1, min(len(lines), start_index + 800)):
        line = lines[index]
        if not line.strip():
            continue
        if _indent_width(line) <= base_indent:
            break
        end = index + 1
    return end


def _brace_end(lines: list[str], start_index: int) -> int:
    depth = 0
    seen_open = False
    for index in range(start_index, min(len(lines), start_index + 800)):
        line = lines[index]
        depth += line.count("{") - line.count("}")
        if "{" in line:
            seen_open = True
        if seen_open and depth <= 0:
            return index + 1
    return min(len(lines), start_index + 40)


def extract_symbols(text: str, lang: str) -> list[dict[str, Any]]:
    """Extract top-level and nested symbols with a regex parser.

    The result is deliberately coarse: names, kinds and line ranges. It is
    enough for "read one function" and duplicate-read hints; it is not a
    substitute for an AST and the UI must label it as regex-based.
    """
    lines = text.splitlines()
    found: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()

    def add(name: str, kind: str, line: int, end: int, signature: str) -> None:
        key = (name, line)
        if not name or key in seen or len(found) >= 500:
            return
        seen.add(key)
        found.append({
            "name": name, "kind": kind, "line": line, "end_line": max(line, end),
            "signature": signature.strip()[:200],
        })

    if lang == "python":
        for index, line in enumerate(lines):
            match = _PY_DEF.match(line)
            if not match:
                continue
            name = match.group("name")
            kind = "class" if re.match(r"^[ \t]*class\b", line) else "function"
            base = _indent_width(line)
            add(name, kind, index + 1, _python_end(lines, index, base), line)
        return found

    if lang in _BRACE_LANGS:
        for index, line in enumerate(lines):
            match = None
            for pattern in (_JS_DEF, _GO_DEF, _RUST_DEF, _JAVA_DEF):
                match = pattern.match(line)
                if match:
                    break
            if not match:
                continue
            groups = match.groupdict()
            name = groups.get("fn") or groups.get("cls") or groups.get("type") or groups.get("var") or ""
            if not name:
                continue
            kind = "class" if (groups.get("cls") or groups.get("type")) else "function"
            add(name, kind, index + 1, _brace_end(lines, index), line)
        return found

    # Unknown language: index the file body, no symbols. This is reported as a
    # capability gap rather than silently pretending symbols were extracted.
    return found


class FileIndex:
    def __init__(
        self,
        db_path: str | Path,
        root: str | Path,
        *,
        max_files: int = DEFAULT_INDEX_MAX_FILES,
        max_file_bytes: int = DEFAULT_INDEX_MAX_FILE_BYTES,
        refresh_seconds: float = DEFAULT_INDEX_REFRESH_SECONDS,
        max_read_rows: int = DEFAULT_INDEX_MAX_READ_ROWS,
    ) -> None:
        self.db_path = Path(db_path)
        self.root = Path(root).resolve()
        self.max_files = max_files
        self.max_file_bytes = max_file_bytes
        self.refresh_seconds = refresh_seconds
        self.max_read_rows = max(10, int(max_read_rows))
        self._read_writes = 0
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._update_lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.db_path), timeout=10.0, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA busy_timeout=10000")
        self.fts_enabled = True
        self._create_schema()

    # ---------------------------------------------------------------- schema

    def _create_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS files(
                    id INTEGER PRIMARY KEY,
                    path TEXT NOT NULL UNIQUE,
                    mtime_ns INTEGER NOT NULL,
                    size INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    lang TEXT NOT NULL DEFAULT '',
                    lines INTEGER NOT NULL DEFAULT 0,
                    indexed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS symbols(
                    id INTEGER PRIMARY KEY,
                    file_id INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    line INTEGER NOT NULL,
                    end_line INTEGER NOT NULL,
                    signature TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
                CREATE INDEX IF NOT EXISTS idx_symbols_file ON symbols(file_id);
                CREATE TABLE IF NOT EXISTS file_reads(
                    session_id TEXT NOT NULL,
                    path TEXT NOT NULL,
                    sha256 TEXT NOT NULL,
                    first_line INTEGER NOT NULL,
                    last_line INTEGER NOT NULL,
                    count INTEGER NOT NULL DEFAULT 1,
                    last_at TEXT NOT NULL,
                    PRIMARY KEY(session_id, path, first_line, last_line, sha256)
                );
                CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
                """
            )
            self._ensure_read_columns()
            try:
                self._conn.execute(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS files_fts USING fts5(path, content, tokenize='unicode61')"
                )
            except sqlite3.OperationalError:
                self.fts_enabled = False

    # ---------------------------------------------------------------- update

    def _ensure_read_columns(self) -> None:
        """Add read-ledger context columns without dropping an existing index."""
        columns = {row["name"] for row in self._conn.execute("PRAGMA table_info(file_reads)")}
        additions = {
            "agent_id": "TEXT NOT NULL DEFAULT ''",
            "turn_id": "TEXT NOT NULL DEFAULT ''",
            "mtime_ns": "INTEGER NOT NULL DEFAULT 0",
            "full_sha256": "TEXT NOT NULL DEFAULT ''",
        }
        for name, ddl in additions.items():
            if name not in columns:
                self._conn.execute(f"ALTER TABLE file_reads ADD COLUMN {name} {ddl}")

    def update(self, *, force: bool = False, progress: Any | None = None) -> IndexUpdate:
        """Refresh the index.

        Concurrent callers do not queue: the second one returns the last
        recorded counters with ``throttled=True``. That keeps a burst of tool
        calls from walking the tree N times while one walk is already running.
        """
        if not self._update_lock.acquire(blocking=False):
            stats = IndexUpdate(**{k: int(v) for k, v in self._stats_meta().items()})
            stats.total_files = self._count("files")
            stats.throttled = True
            return stats
        try:
            return self._update_locked(force=force, progress=progress)
        finally:
            self._update_lock.release()

    def _update_locked(self, *, force: bool = False, progress: Any | None = None) -> IndexUpdate:
        started = time.perf_counter()
        with self._lock:
            last = self._meta_get("last_update_epoch")
            if not force and last:
                try:
                    if time.time() - float(last) < self.refresh_seconds:
                        stats = IndexUpdate(**{k: int(v) for k, v in self._stats_meta().items()})
                        stats.total_files = self._count("files")
                        stats.throttled = True
                        return stats
                except (TypeError, ValueError):
                    pass

        result = IndexUpdate()
        seen: set[str] = set()
        candidates = list(self._walk())
        total = len(candidates)
        scanned = 0

        def report() -> None:
            if progress is None:
                return
            try:
                progress({
                    "scanned": scanned, "total": total,
                    "indexed": result.indexed, "updated": result.updated,
                    "unchanged": result.unchanged, "removed": result.removed,
                    "skipped": result.skipped,
                })
            except Exception:  # noqa: BLE001
                pass

        with self._lock:
            existing = {
                row["path"]: row for row in self._conn.execute(
                    "SELECT id, path, mtime_ns, size, sha256 FROM files"
                ).fetchall()
            }

        for absolute, relative, lang in candidates:
            scanned += 1
            if scanned % 100 == 0:
                report()
            if len(seen) >= self.max_files:
                result.skipped += 1
                continue
            try:
                stat = absolute.stat()
            except OSError:
                result.skipped += 1
                continue
            if stat.st_size > self.max_file_bytes:
                result.skipped += 1
                continue
            seen.add(relative)
            previous = existing.get(relative)
            if (
                previous is not None
                and previous["mtime_ns"] == stat.st_mtime_ns
                and previous["size"] == stat.st_size
            ):
                result.unchanged += 1
                continue
            try:
                data = absolute.read_bytes()
            except OSError:
                result.skipped += 1
                continue
            if not _is_probably_text(data):
                result.skipped += 1
                with self._lock, self._conn:
                    self._delete_path(relative)
                continue
            text = data.decode("utf-8", errors="replace")
            digest = _sha256(data)
            with self._lock, self._conn:
                if previous is None:
                    cursor = self._conn.execute(
                        "INSERT INTO files(path, mtime_ns, size, sha256, lang, lines, indexed_at)"
                        " VALUES (?,?,?,?,?,?,?)",
                        (relative, stat.st_mtime_ns, stat.st_size, digest, lang,
                         text.count("\n") + 1, _now()),
                    )
                    file_id = int(cursor.lastrowid)
                    result.indexed += 1
                else:
                    file_id = int(previous["id"])
                    self._conn.execute(
                        "UPDATE files SET mtime_ns=?, size=?, sha256=?, lang=?, lines=?, indexed_at=?"
                        " WHERE id=?",
                        (stat.st_mtime_ns, stat.st_size, digest, lang,
                         text.count("\n") + 1, _now(), file_id),
                    )
                    self._conn.execute("DELETE FROM symbols WHERE file_id=?", (file_id,))
                    result.updated += 1
                self._write_fts(file_id, relative, text)
                symbols = extract_symbols(text, lang)
                if symbols:
                    self._conn.executemany(
                        "INSERT INTO symbols(file_id, name, kind, line, end_line, signature)"
                        " VALUES (?,?,?,?,?,?)",
                        [(file_id, item["name"], item["kind"], item["line"],
                          item["end_line"], item["signature"]) for item in symbols],
                    )

        with self._lock, self._conn:
            for relative in set(existing) - seen:
                self._delete_path(relative)
                result.removed += 1
            result.total_files = self._count("files")
            self._set_meta("last_update_epoch", str(time.time()))
            self._set_meta("last_update_at", _now())
            for key, value in (
                ("indexed", result.indexed), ("updated", result.updated),
                ("unchanged", result.unchanged), ("removed", result.removed),
                ("skipped", result.skipped), ("duration_ms", 0),
            ):
                self._set_meta(f"last_{key}", str(value))

        result.duration_ms = int((time.perf_counter() - started) * 1000)
        report()
        return result

    def _walk(self) -> Iterable[tuple[Path, str, str]]:
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames[:] = [
                name for name in dirnames
                if name.lower() not in SKIP_DIRS and not name.startswith(".")
            ]
            for filename in filenames:
                absolute = Path(dirpath) / filename
                if not absolute.is_file():
                    continue
                lang = _lang_for(absolute)
                if absolute.suffix.lower() not in TEXT_EXTS and not lang:
                    continue
                try:
                    relative = absolute.relative_to(self.root).as_posix()
                except ValueError:
                    continue
                yield absolute, relative, lang

    def _write_fts(self, file_id: int, path: str, content: str) -> None:
        if not self.fts_enabled:
            return
        try:
            self._conn.execute("DELETE FROM files_fts WHERE rowid=?", (file_id,))
            self._conn.execute(
                "INSERT INTO files_fts(rowid, path, content) VALUES (?,?,?)",
                (file_id, path, content),
            )
        except sqlite3.OperationalError:
            self.fts_enabled = False

    def _delete_path(self, relative: str) -> None:
        row = self._conn.execute("SELECT id FROM files WHERE path=?", (relative,)).fetchone()
        if row is None:
            return
        file_id = int(row["id"])
        self._conn.execute("DELETE FROM symbols WHERE file_id=?", (file_id,))
        if self.fts_enabled:
            self._conn.execute("DELETE FROM files_fts WHERE rowid=?", (file_id,))
        self._conn.execute("DELETE FROM files WHERE id=?", (file_id,))

    # ---------------------------------------------------------------- query

    def search(self, query: str, *, limit: int = 20, ext: str | None = None) -> list[dict[str, Any]]:
        tokens = re.findall(r"[0-9A-Za-z_\u4e00-\u9fff]+", query or "")
        tokens = [token for token in tokens if len(token) >= 2][:8]
        if not tokens:
            return []
        limit = max(1, min(int(limit), 100))
        with self._lock:
            rows: list[sqlite3.Row] = []
            if self.fts_enabled:
                match = " AND ".join(f'"{token}"*' for token in tokens)
                try:
                    rows = self._conn.execute(
                        "SELECT f.path AS path, bm25(files_fts) AS score,"
                        " snippet(files_fts, 1, '<<', '>>', '…', 12) AS snippet"
                        " FROM files_fts JOIN files f ON f.id = files_fts.rowid"
                        " WHERE files_fts MATCH ? ORDER BY score LIMIT ?",
                        (match, limit * 4),
                    ).fetchall()
                except sqlite3.OperationalError:
                    rows = []
            if not rows:
                like = f"%{tokens[0]}%"
                rows = self._conn.execute(
                    "SELECT path, 0.0 AS score, substr(content, 1, 200) AS snippet"
                    " FROM files_fts WHERE content LIKE ? LIMIT ?" if self.fts_enabled else
                    "SELECT path, 0.0 AS score, '' AS snippet FROM files WHERE path LIKE ? LIMIT ?",
                    (like, limit * 4),
                ).fetchall()
        results = []
        for row in rows:
            path = row["path"]
            if ext and not path.lower().endswith(ext.lower()):
                continue
            results.append({
                "path": path,
                "score": round(float(row["score"] or 0.0), 4),
                "snippet": (row["snippet"] or "").replace("\n", " ")[:400],
            })
            if len(results) >= limit:
                break
        return results

    def symbols(self, *, name: str | None = None, path: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        sql = (
            "SELECT s.name, s.kind, s.line, s.end_line, s.signature, f.path"
            " FROM symbols s JOIN files f ON f.id = s.file_id WHERE 1=1"
        )
        params: list[Any] = []
        if name:
            sql += " AND s.name = ?"
            params.append(name)
        if path:
            sql += " AND f.path = ?"
            params.append(path.replace("\\", "/"))
        sql += " ORDER BY f.path, s.line LIMIT ?"
        params.append(max(1, min(int(limit), 200)))
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def read_symbol(self, name: str, *, path: str | None = None) -> dict[str, Any] | None:
        matches = self.symbols(name=name, path=path, limit=5)
        if not matches:
            return None
        chosen = matches[0]
        absolute = (self.root / chosen["path"]).resolve()
        try:
            absolute.relative_to(self.root)
        except ValueError:
            return None
        try:
            lines = absolute.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return None
        start = max(1, int(chosen["line"]))
        end = min(len(lines), max(start, int(chosen["end_line"])))
        return {
            **chosen,
            "text": "\n".join(lines[start - 1:end]),
            "total_lines": len(lines),
            "alternatives": [m for m in matches[1:]],
        }

    def record_read(
        self,
        *,
        session_id: str,
        path: str,
        version: str,
        first_line: int,
        last_line: int,
        agent_id: str = "",
        turn_id: str = "",
        full_sha256: str = "",
        mtime_ns: int = 0,
    ) -> dict[str, Any]:
        """Record one read and describe how it relates to earlier reads.

        ``version`` is the version token carried by the read result itself
        (the official file tool prints ``hash:<sha256[:12]>``), so the ledger
        never guesses whether the bytes on disk changed.

        The return value is advisory only. Callers may show it to the Agent or
        the user; nothing here blocks or rewrites a read.
        """
        previous_reads = 0
        previous_version = ""
        changed = False
        with self._lock, self._conn:
            latest = self._conn.execute(
                "SELECT sha256, mtime_ns FROM file_reads WHERE session_id=? AND path=?"
                " ORDER BY last_at DESC LIMIT 1",
                (session_id, path),
            ).fetchone()
            if latest is not None:
                previous_version = str(latest["sha256"])
                changed = previous_version != version
            exact = self._conn.execute(
                "SELECT count FROM file_reads WHERE session_id=? AND path=? AND first_line=?"
                " AND last_line=? AND sha256=?",
                (session_id, path, first_line, last_line, version),
            ).fetchone()
            previous_reads = int(exact["count"]) if exact else 0
            if exact:
                self._conn.execute(
                    "UPDATE file_reads SET count=count+1, last_at=?, agent_id=?, turn_id=?,"
                    " mtime_ns=?, full_sha256=? WHERE session_id=? AND path=? AND first_line=?"
                    " AND last_line=? AND sha256=?",
                    (_now(), agent_id, turn_id, mtime_ns, full_sha256, session_id, path,
                     first_line, last_line, version),
                )
            else:
                self._conn.execute(
                    "INSERT INTO file_reads(session_id, path, sha256, first_line, last_line,"
                    " count, last_at, agent_id, turn_id, mtime_ns, full_sha256)"
                    " VALUES (?,?,?,?,?,1,?,?,?,?,?)",
                    (session_id, path, version, first_line, last_line, _now(), agent_id,
                     turn_id, mtime_ns, full_sha256),
                )
            # Prior reads only: the row just written would otherwise always
            # "overlap" itself and make every first read look like a repeat.
            overlaps = self._conn.execute(
                "SELECT first_line, last_line, count FROM file_reads WHERE session_id=? AND path=?"
                " AND sha256=? AND NOT (last_line < ? OR first_line > ?)"
                " AND NOT (first_line=? AND last_line=?) LIMIT 10",
                (session_id, path, version, first_line, last_line, first_line, last_line),
            ).fetchall()
            # Bounded ledger: a long-lived session would otherwise accumulate
            # one row per read window forever. The count is a PK-prefix scan on
            # a small table and reads are model-tool frequency, not hot-path.
            self._read_writes += 1
            rows = self._conn.execute(
                "SELECT COUNT(*) AS n FROM file_reads WHERE session_id=?", (session_id,),
            ).fetchone()
            if rows is not None and int(rows["n"]) > self.max_read_rows:
                self._prune_reads_locked(session_id)

        repeat = previous_reads > 0
        if changed:
            hint = (
                f"文件在上次读取后已变更（{previous_version} → {version}），"
                "之前读到的内容可能已过期，建议重新读取。"
            )
        elif repeat:
            hint = (
                f"这是本会话第 {previous_reads + 1} 次读取 {path} 的同一区间，"
                "内容未变，可复用已有结果。"
            )
        else:
            hint = ""
        return {
            "path": path,
            "version": version,
            "full_sha256": full_sha256,
            "changed": changed,
            "previous_version": previous_version,
            "repeat": repeat,
            "repeat_count": previous_reads,
            "first_line": first_line,
            "last_line": last_line,
            "agent_id": agent_id,
            "turn_id": turn_id,
            "overlaps": [
                {"first_line": int(row["first_line"]), "last_line": int(row["last_line"])}
                for row in overlaps
            ],
            "hint": hint,
        }

    def _prune_reads_locked(self, session_id: str) -> int:
        """Keep the newest ``max_read_rows`` windows for one session."""
        cursor = self._conn.execute(
            "DELETE FROM file_reads WHERE session_id=? AND rowid NOT IN ("
            " SELECT rowid FROM file_reads WHERE session_id=? ORDER BY last_at DESC, rowid DESC LIMIT ?)",
            (session_id, session_id, self.max_read_rows),
        )
        return int(cursor.rowcount or 0)

    def count_reads(self, session_id: str | None = None) -> int:
        with self._lock:
            if session_id is None:
                return self._count("file_reads")
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM file_reads WHERE session_id=?", (session_id,),
            ).fetchone()
            return int(row["n"]) if row else 0

    def note_read(self, session_id: str, path: str, sha256_value: str, first_line: int, last_line: int,
                  *, agent_id: str = "", turn_id: str = "") -> dict[str, Any]:
        """Backward-compatible wrapper used by ``read_symbol``."""
        advice = self.record_read(
            session_id=session_id, path=path, version=sha256_value[:12],
            first_line=first_line, last_line=last_line,
            agent_id=agent_id, turn_id=turn_id, full_sha256=sha256_value,
        )
        return {
            "repeat": advice["repeat"],
            "previous_reads": advice["repeat_count"],
            "changed": advice["changed"],
            "hint": advice["hint"],
        }

    def file_sha256(self, relative: str) -> str | None:
        with self._lock:
            row = self._conn.execute("SELECT sha256 FROM files WHERE path=?", (relative,)).fetchone()
        return row["sha256"] if row else None

    def file_mtime_ns(self, relative: str) -> int | None:
        with self._lock:
            row = self._conn.execute("SELECT mtime_ns FROM files WHERE path=?", (relative,)).fetchone()
        return int(row["mtime_ns"]) if row else None

    def status(self) -> dict[str, Any]:
        with self._lock:
            files = self._count("files")
            symbols = self._count("symbols")
            reads = self._count("file_reads")
            languages = self._conn.execute(
                "SELECT lang, COUNT(*) AS n FROM files WHERE lang<>'' GROUP BY lang ORDER BY n DESC LIMIT 6"
            ).fetchall()
        return {
            "root": str(self.root),
            "index_path": str(self.db_path),
            "files": files,
            "symbols": symbols,
            "read_ledger_rows": reads,
            "fts5": self.fts_enabled,
            "parser": "regex",
            "last_update_at": self._meta_get("last_update_at"),
            "db_bytes": self.db_path.stat().st_size if self.db_path.exists() else 0,
            "languages": {row["lang"]: row["n"] for row in languages},
        }

    def reset(self) -> None:
        with self._lock, self._conn:
            for table in ("symbols", "file_reads", "files", "meta"):
                self._conn.execute(f"DELETE FROM {table}")
            if self.fts_enabled:
                self._conn.execute("DELETE FROM files_fts")

    def close(self) -> None:
        """Flush the WAL and release the handle; safe to call twice."""
        with self._lock:
            try:
                self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
            try:
                self._conn.close()
            except sqlite3.ProgrammingError:
                pass

    # ---------------------------------------------------------------- helpers

    def _count(self, table: str) -> int:
        return int(self._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

    def _meta_get(self, key: str) -> str | None:
        row = self._conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None

    def _set_meta(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO meta(key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )

    def _stats_meta(self) -> dict[str, str]:
        return {
            "indexed": self._meta_get("last_indexed") or "0",
            "updated": self._meta_get("last_updated") or "0",
            "unchanged": self._meta_get("last_unchanged") or "0",
            "removed": self._meta_get("last_removed") or "0",
            "skipped": self._meta_get("last_skipped") or "0",
        }


_INDEXES: dict[str, FileIndex] = {}
_INDEX_LOCK = threading.Lock()


def index_path_for(root: Path) -> Path:
    digest = hashlib.sha1(str(root.resolve()).casefold().encode("utf-8")).hexdigest()[:16]
    return index_dir() / digest / "index.db"


def index_for(root: str | Path) -> FileIndex:
    resolved = str(Path(root).resolve())
    key = resolved.casefold()
    with _INDEX_LOCK:
        existing = _INDEXES.get(key)
        if existing is not None:
            return existing
        created = FileIndex(index_path_for(Path(resolved)), resolved)
        _INDEXES[key] = created
        return created


def close_all() -> None:
    with _INDEX_LOCK:
        for index in _INDEXES.values():
            try:
                index.close()
            except Exception:  # noqa: BLE001
                pass
        _INDEXES.clear()
