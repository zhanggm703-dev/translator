# Organization: zhanggaoming
"""Document DOM: 统一文档结构，Word/PPT/Excel 全部映射为 TextNode 树"""
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class TextNode:
    """文档中可翻译的最小文本单元（对应一个 Run 或 Cell）。

    LLM 永远只认识 TextNode，不知道 Office 格式。
    """
    id: str                                    # 唯一标识
    text: str                                  # 待翻译原文
    translated: str = ""                       # 翻译后文本

    # ── 格式快照（翻译前保存，回填时恢复）──
    font_name: str = ""
    font_size: float = 0.0                     # pt
    font_bold: bool = False
    font_italic: bool = False
    font_underline: bool = False
    font_color: str = ""                       # RGB hex

    # ── 上下文 ──
    context_before: str = ""                   # 同段落前一节点的文本
    context_after: str = ""                    # 同段落后一节点的文本

    # ── 层级信息 ──
    node_type: str = ""                        # "run" | "cell" | "shape_text"
    parent_type: str = ""                      # "paragraph" | "table" | "shape"
    slide_idx: int = -1                        # PPT 专用
    sheet_name: str = ""                       # Excel 专用

    # ── 回写引用（python-docx/pptx 原生对象，不能序列化）──
    parent_ref: Any = None
    extra: dict = field(default_factory=dict)  # 处理器自定义数据


@dataclass
class DocumentNode:
    """文档顶级容器，保存结构元数据用于翻译前后对比"""
    doc_type: str = ""                         # "pptx" | "docx" | "xlsx"
    page_count: int = 0                        # slides / pages / sheets
    shape_count: int = 0
    table_count: int = 0
    image_count: int = 0
    nodes: list = field(default_factory=list)  # List[TextNode]


def build_context(nodes: list) -> None:
    """为同段落内的相邻节点填充上下文。

    遍历 nodes，将同一 parent_ref 的相邻节点链接起来。
    """
    if not nodes:
        return
    # 按 parent_ref 分组
    groups = {}
    for n in nodes:
        key = id(n.parent_ref) if n.parent_ref is not None else None
        if key not in groups:
            groups[key] = []
        groups[key].append(n)

    for group in groups.values():
        for i, node in enumerate(group):
            if i > 0:
                node.context_before = group[i - 1].text
            if i < len(group) - 1:
                node.context_after = group[i + 1].text
