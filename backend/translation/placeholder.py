# Organization: zhanggaoming
"""
Placeholder 保护器：翻译前将 URL/Email/代码/变量等替换为占位符，
LLM 永远看不到原文中的特殊内容，翻译后再恢复。
"""
import re
from typing import Dict, Tuple, List
from loguru import logger


# ── 保护规则：按优先级排序 ──
_PROTECT_RULES: List[Tuple[str, str, str]] = [
    ("CODE_BLOCK", r'```[\s\S]*?```', "{{CODE_BLOCK_{i}}}"),
    ("INLINE_CODE", r'`[^`\n]+`', "{{CODE_{i}}}"),
    ("URL", r'https?://[^\s<>"\')\\]+', "{{URL_{i}}}"),
    ("EMAIL", r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', "{{EMAIL_{i}}}"),
    ("UUID", r'\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b', "{{UUID_{i}}}"),
    ("IP", r'\b(?:\d{1,3}\.){3}\d{1,3}\b', "{{IP_{i}}}"),
    ("HTML_TAG", r'</?[a-z][a-z0-9]*(?:\s[^>]*)?>', "{{TAG_{i}}}"),
]


class PlaceholderProtector:
    """保护文本中的特殊内容，防止 LLM 篡改。"""

    def __init__(self):
        self._counter = 0

    def _next_id(self) -> str:
        self._counter += 1
        return f"{self._counter:04d}"

    def protect(self, text: str) -> Tuple[str, Dict[str, str]]:
        """保护文本中所有特殊内容，返回 (protected_text, placeholder_map)。"""
        if not text or not text.strip():
            return text, {}

        placeholder_map: Dict[str, str] = {}
        working = text

        for name, pattern, template in _PROTECT_RULES:
            matches = list(re.finditer(pattern, working, re.IGNORECASE))
            if not matches:
                continue
            for m in reversed(matches):
                original = m.group(0)
                pid = self._next_id()
                placeholder = template.replace("{i}", pid)
                placeholder_map[placeholder] = original
                working = working[:m.start()] + placeholder + working[m.end():]

        return working, placeholder_map

    def recover(self, text: str, placeholder_map: Dict[str, str]) -> str:
        """恢复占位符为原始内容。支持嵌套占位符（多轮恢复直到稳定）。"""
        if not placeholder_map:
            return text
        working = text
        # 多轮恢复：占位符可能嵌套（如 URL 在 HTML tag 内）
        for _ in range(3):
            changed = False
            for placeholder, original in placeholder_map.items():
                if placeholder in working:
                    working = working.replace(placeholder, original)
                    changed = True
            if not changed:
                break
        remaining = re.findall(r'\{\{[A-Z_]+_\d{4}\}\}', working)
        if remaining:
            logger.warning(f"[Placeholder] 翻译结果中存在未恢复的占位符: {remaining[:5]}")
        return working


_protector = PlaceholderProtector()


def protect_text(text: str) -> Tuple[str, Dict[str, str]]:
    return _protector.protect(text)


def recover_text(text: str, placeholder_map: Dict[str, str]) -> str:
    return _protector.recover(text, placeholder_map)
