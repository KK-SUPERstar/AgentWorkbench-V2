from __future__ import annotations

import re
from dataclasses import dataclass


class PatchError(ValueError):
    pass


@dataclass(frozen=True)
class PatchResult:
    text: str
    added: int
    removed: int
    hunks: int


_HUNK_RE = re.compile(r"^@@\s+-(\d+)(?:,(\d+))?\s+\+(\d+)(?:,(\d+))?\s+@@")


def _split_original(text: str) -> list[str]:
    return text.splitlines(keepends=True)


def _newline_for(lines: list[str]) -> str:
    for line in lines:
        if line.endswith("\r\n"):
            return "\r\n"
        if line.endswith("\n"):
            return "\n"
    return "\n"


def apply_unified_diff(original: str, patch: str) -> PatchResult:
    """Apply a unified diff to text.

    Supports multiple hunks, context validation, add/delete lines and
    '\\ No newline at end of file'. Raises PatchError on any mismatch so a
    partially applied patch is never written.
    """
    if not patch.strip():
        raise PatchError("patch 为空")

    lines = [line.rstrip("\r") for line in patch.splitlines()]
    # Skip mail headers / diff --git / index / --- / +++ preamble.
    hunks: list[tuple[int, int, int, int, list[str]]] = []
    i = 0
    while i < len(lines):
        m = _HUNK_RE.match(lines[i])
        if not m:
            i += 1
            continue
        old_start = int(m.group(1))
        old_count = int(m.group(2) or "1")
        new_start = int(m.group(3))
        new_count = int(m.group(4) or "1")
        i += 1
        body: list[str] = []
        while i < len(lines) and not _HUNK_RE.match(lines[i]):
            body.append(lines[i])
            i += 1
        hunks.append((old_start, old_count, new_start, new_count, body))

    if not hunks:
        raise PatchError("patch 中没有找到 @@ hunk 头")

    orig = _split_original(original)
    newline = _newline_for(orig)
    out: list[str] = []
    cursor = 0
    total_added = 0
    total_removed = 0

    for old_start, old_count, new_start, new_count, body in hunks:
        target = 0 if old_start == 0 else old_start - 1
        if target < cursor:
            raise PatchError(f"hunk 重叠或乱序：@@ -{old_start}")
        if target > len(orig):
            raise PatchError(f"hunk 起点超出文件：@@ -{old_start}")
        out.extend(orig[cursor:target])
        cursor = target

        seen_old = 0
        seen_new = 0
        for raw in body:
            if raw.startswith("\\"):
                # No newline marker: strip the trailing newline from the last emitted line.
                if out:
                    out[-1] = out[-1].rstrip("\r\n")
                continue
            if raw == "":
                # Tolerate an empty line as blank context (some models emit it).
                prefix, text = " ", ""
            else:
                prefix, text = raw[0], raw[1:]

            if prefix == " ":
                if cursor >= len(orig) or orig[cursor].rstrip("\r\n") != text:
                    actual = orig[cursor].rstrip("\r\n") if cursor < len(orig) else "<EOF>"
                    raise PatchError(f"上下文不匹配（原文件第 {cursor + 1} 行）：期望 {text!r}，实际 {actual!r}")
                out.append(orig[cursor])
                cursor += 1
                seen_old += 1
                seen_new += 1
            elif prefix == "-":
                if cursor >= len(orig) or orig[cursor].rstrip("\r\n") != text:
                    actual = orig[cursor].rstrip("\r\n") if cursor < len(orig) else "<EOF>"
                    raise PatchError(f"删除行不匹配（原文件第 {cursor + 1} 行）：期望 {text!r}，实际 {actual!r}")
                cursor += 1
                seen_old += 1
                total_removed += 1
            elif prefix == "+":
                out.append(text + newline)
                seen_new += 1
                total_added += 1
            else:
                raise PatchError(f"无法识别的 patch 行：{raw!r}")

        if seen_old != old_count or seen_new != new_count:
            raise PatchError(
                f"hunk 行数不符：头声明 -{old_count}/+{new_count}，实际 -{seen_old}/+{seen_new}"
            )

    out.extend(orig[cursor:])
    return PatchResult(text="".join(out), added=total_added, removed=total_removed, hunks=len(hunks))
