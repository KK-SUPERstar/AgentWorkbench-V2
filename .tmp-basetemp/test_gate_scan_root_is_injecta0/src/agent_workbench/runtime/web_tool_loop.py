"""网页 Agent 的工具代理循环。

网页端的模型只负责"想"，工具由 AgentWorkbench 在本地执行：
    网页模型 --(结构化工具请求)--> WebToolLoop --> LocalMCPClient --> mcp_server --> 本地文件/命令
    ^                                                                        |
    +----------------------------(工具结果回填)--------------------------------+

这样网页 Agent 不需要模型 API Key，也不需要平台支持函数调用，就能完成
读代码、改代码、跑测试、看反馈、继续迭代的闭环。所有调用都经过参数校验与
Server 端权限约束，网页返回的任意文本不会被直接执行。
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from agent_workbench.mcp_client import LocalMCPClient

TOOL_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def build_protocol(tools_desc: str) -> str:
    return f"""【工作协议】
你在 AgentWorkbench 的受控工作区里工作。你不能直接读写文件或执行命令，只能通过本地工具代理。
需要调用工具时，整条回复只输出一个 JSON 代码块，例如：
```json
{{"tool": "read_file", "arguments": {{"path": "calc.py"}}}}
```
规则：
1. 一次只调用一个工具，不要在代码块前后写任何解释。
2. 工具结果会以「工具结果（工具名）」开头返回给你，然后你继续下一步。
3. 没有工具可调用时，直接给出最终答复，并以 FINAL: 开头。
4. 不要臆造文件内容；不确定就先 list_dir 或 read_file。
5. 路径一律相对工作区根目录。

可用工具：
{tools_desc}"""


@dataclass
class ToolCall:
    name: str
    arguments: dict[str, Any]
    raw: str


def _iter_json_objects(text: str):
    """在任意文本里找平衡的 JSON 对象，兼容代码块被 UI 搅拌过的情况。"""
    for start, ch in enumerate(text):
        if ch != "{":
            continue
        depth = 0
        in_str = False
        escaped = False
        for idx in range(start, len(text)):
            c = text[idx]
            if in_str:
                if escaped:
                    escaped = False
                elif c == "\\":
                    escaped = True
                elif c == '"':
                    in_str = False
                continue
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    yield text[start : idx + 1]
                    break


def parse_tool_call(text: str) -> ToolCall | None:
    for match in TOOL_BLOCK.finditer(text):
        try:
            data = json.loads(match.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and isinstance(data.get("tool"), str):
            args = data.get("arguments") or data.get("args") or {}
            return ToolCall(name=data["tool"], arguments=args if isinstance(args, dict) else {}, raw=match.group(0))
    # 兜底：网页代码块常被复制/折叠按钮污染，直接扫平衡 JSON
    for candidate in _iter_json_objects(text):
        try:
            data = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and isinstance(data.get("tool"), str):
            args = data.get("arguments") or data.get("args") or {}
            return ToolCall(
                name=data["tool"], arguments=args if isinstance(args, dict) else {}, raw=candidate
            )
    return None


@dataclass
class ToolLoopResult:
    status: str
    final: str
    rounds: list[dict[str, Any]] = field(default_factory=list)
    elapsed_s: float = 0.0


class WebToolLoop:
    def __init__(
        self,
        adapter,
        client: LocalMCPClient,
        *,
        max_rounds: int = 12,
        max_result_chars: int = 4000,
        on_event: Callable[[dict[str, Any]], None] | None = None,
        transcript: Path | None = None,
    ):
        self.adapter = adapter
        self.client = client
        self.max_rounds = max_rounds
        self.max_result_chars = max_result_chars
        self.on_event = on_event
        self.transcript = transcript

    def _log(self, record: dict[str, Any]) -> None:
        if self.on_event:
            try:
                self.on_event(record)
            except Exception:
                pass
        if self.transcript:
            with self.transcript.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    async def run(self, task: str) -> ToolLoopResult:
        started = time.perf_counter()
        rounds: list[dict[str, Any]] = []
        prompt = build_protocol(self.client.describe_tools()) + "\n\n【任务】\n" + task
        await self.adapter.send_message(prompt)
        await self.adapter.wait_for_completion()

        for index in range(1, self.max_rounds + 1):
            reply = await self.adapter.get_output()
            call = parse_tool_call(reply)
            if call is None and len(reply.strip()) < 2:
                # 网页偶发空回复：催一次，别把空白当结论
                await self.adapter.send_message("请继续：需要工具就输出工具调用 JSON，完成任务就用 FINAL: 总结。")
                await self.adapter.wait_for_completion()
                continue
            if call is None:
                self._log({"round": index, "type": "final", "reply": reply})
                return ToolLoopResult(
                    status="completed", final=reply, rounds=rounds,
                    elapsed_s=round(time.perf_counter() - started, 1),
                )

            t0 = time.perf_counter()
            result = await self.client.call(call.name, call.arguments)
            ok = bool(result.get("ok"))
            payload = json.dumps(result, ensure_ascii=False)
            record = {
                "round": index,
                "type": "tool",
                "tool": call.name,
                "arguments": call.arguments,
                "ok": ok,
                "ms": round((time.perf_counter() - t0) * 1000, 1),
                "result_excerpt": payload[:600],
                "exit_code": result.get("exit_code"),
                "error": result.get("error"),
            }
            rounds.append(record)
            self._log(record)

            excerpt = payload[: self.max_result_chars]
            await self.adapter.send_message(
                f"工具结果（{call.name}）：\n{excerpt}\n\n请继续；如果任务已完成，用 FINAL: 开头给出结论。"
            )
            await self.adapter.wait_for_completion()

        return ToolLoopResult(
            status="max_rounds", final=await self.adapter.get_output(), rounds=rounds,
            elapsed_s=round(time.perf_counter() - started, 1),
        )
