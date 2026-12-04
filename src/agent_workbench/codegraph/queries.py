"""固定只读查询模板（规格 §5.3：禁止模型输入 Cypher）。

模板按 G0 实测 schema 编写（docs/canvas/cgc-compatibility.md）：
- 标签 Repository 已知；File/Class/Function 在 CGC 0.6.13 上无事实（B2）。
- 模板只读、参数化、无用户字符串拼接。
"""

from __future__ import annotations

# 结构视图：仓库级事实（G0 实测唯一可用）
PROJECT_REPOSITORY = {
    "name": "项目仓库节点",
    "cypher": "MATCH (r:Repository) RETURN r.name AS name, r.path AS path",
    "params": {},
    "mappers": {
        "name": ("kind", "project", "label", "Repository"),
        "path": ("source_refs", None),
    },
}

# 文件/符号事实：B2 阻塞期间返回空事实 + 明确警告，不合成节点。
PROJECT_FILE_SYMBOLS = {
    "name": "文件与符号事实",
    "cypher": (
        "MATCH (n) WHERE n.file_path IS NOT NULL "
        "RETURN labels(n) AS label, n.name AS name, n.file_path AS file, "
        "n.start_line AS start_line, n.end_line AS end_line LIMIT :limit"
    ),
    "params": {"limit": 100},
    "warnings": [
        "CGC 0.6.13 在本环境不产生 File/Class/Function 事实（G0 B2）；"
        "此查询返回空结果是真实事实，不是「无依赖」的证明。",
    ],
}


def project_structure() -> dict[str, object]:
    return PROJECT_REPOSITORY


def file_symbol_query(limit: int = 100) -> dict[str, object]:
    params = dict(PROJECT_FILE_SYMBOLS["params"])
    params["limit"] = max(1, min(500, int(limit)))
    return {
        "name": PROJECT_FILE_SYMBOLS["name"],
        "cypher": PROJECT_FILE_SYMBOLS["cypher"],
        "params": params,
        "warnings": list(PROJECT_FILE_SYMBOLS["warnings"]),
    }
