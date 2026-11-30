from agent_workbench.runtime.web_tool_loop import build_protocol, parse_tool_call


def test_parse_fenced_json_block():
    text = '```json\n{"tool": "read_file", "arguments": {"path": "a.py"}}\n```'
    call = parse_tool_call(text)
    assert call is not None
    assert call.name == "read_file"
    assert call.arguments == {"path": "a.py"}


def test_parse_json_polluted_by_copy_toolbar():
    # Open WebUI 的代码块会混入"折叠 / 保存 / 复制"和行号，仍要能解析
    text = 'json\n折叠\n保存\n复制\n1\n{"tool": "list_dir", "arguments": {"path": "."}}'
    call = parse_tool_call(text)
    assert call is not None
    assert call.name == "list_dir"
    assert call.arguments == {"path": "."}


def test_parse_returns_none_for_final_answer():
    assert parse_tool_call("FINAL: 全部测试通过") is None


def test_parse_ignores_unrelated_json():
    assert parse_tool_call('{"result": 1}') is None


def test_protocol_lists_tools():
    text = build_protocol("- read_file(path:str)：读文件")
    assert "read_file(path:str)" in text
    assert "FINAL:" in text
