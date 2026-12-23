# Organization: zhanggaoming
"""
输出校验器：检测翻译结果是否损坏了格式/占位符
返回 (is_valid, warnings_list)
"""
import re
from typing import Tuple, List


def validate_translation(original: str, translated: str) -> Tuple[bool, List[str]]:
    """校验翻译结果是否保留了原文的关键格式元素"""
    warnings = []

    # 1. 占位符检查
    _check_placeholders(original, translated, warnings)

    # 2. HTML 标签完整性
    _check_html_tags(original, translated, warnings)

    # 3. Markdown 链接/图片
    _check_markdown_links(original, translated, warnings)

    # 4. 数字完整性
    _check_numbers(original, translated, warnings)

    # 5. 特殊 token（全大写缩写、邮箱、URL）
    _check_tokens(original, translated, warnings)

    return len(warnings) == 0, warnings


def _check_placeholders(original: str, translated: str, warnings: List[str]):
    """检测 {name}, %s, %d, {{var}}, ${var} 等占位符"""
    patterns = [
        (r'\{[a-zA-Z_]\w*\}', '{}'),           # {name}
        (r'\{\{[a-zA-Z_]\w*\}\}', '{{}}'),      # {{var}}
        (r'%[sd]', '%s/%d'),                     # %s, %d
        (r'\$\{[a-zA-Z_]\w*\}', '${}'),          # ${var}
        (r'<[a-zA-Z_]\w*>', '<token>'),          # <token>
        (r'\[\[[a-zA-Z_]\w*\]\]', '[[]]'),       # [[var]]
    ]

    for pattern, label in patterns:
        orig_count = len(re.findall(pattern, original))
        trans_count = len(re.findall(pattern, translated))
        if orig_count != trans_count:
            warnings.append(
                f"占位符数量不匹配 {label}: 原文{orig_count}个 → 译文{trans_count}个"
            )


def _check_html_tags(original: str, translated: str, warnings: List[str]):
    """检测 HTML 标签是否被破坏"""
    # 提取所有标签
    orig_tags = re.findall(r'</?[a-z][a-z0-9]*[^>]*>', original, re.IGNORECASE)
    trans_tags = re.findall(r'</?[a-z][a-z0-9]*[^>]*>', translated, re.IGNORECASE)

    if orig_tags and not trans_tags:
        warnings.append(f"原文有{len(orig_tags)}个HTML标签，译文全部丢失")

    # 检查自闭和标签数量
    orig_selfclose = len(re.findall(r'<(img|br|hr|input|meta|link)[^>]*/?>', original, re.IGNORECASE))
    trans_selfclose = len(re.findall(r'<(img|br|hr|input|meta|link)[^>]*/?>', translated, re.IGNORECASE))
    if orig_selfclose != trans_selfclose:
        warnings.append(f"自闭合标签数量不匹配: {orig_selfclose} → {trans_selfclose}")


def _check_markdown_links(original: str, translated: str, warnings: List[str]):
    """检测 Markdown 链接/图片语法完整性"""
    # [text](url)
    orig_md_links = len(re.findall(r'\[.*?\]\(.*?\)', original))
    trans_md_links = len(re.findall(r'\[.*?\]\(.*?\)', translated))
    if orig_md_links != trans_md_links:
        warnings.append(f"Markdown链接数量不匹配: {orig_md_links} → {trans_md_links}")

    # ![alt](url)
    orig_md_imgs = len(re.findall(r'!\[.*?\]\(.*?\)', original))
    trans_md_imgs = len(re.findall(r'!\[.*?\]\(.*?\)', translated))
    if orig_md_imgs != trans_md_imgs:
        warnings.append(f"Markdown图片数量不匹配: {orig_md_imgs} → {trans_md_imgs}")

    # 代码块 ```
    orig_code = original.count('```')
    trans_code = translated.count('```')
    if orig_code != trans_code:
        warnings.append(f"代码块标记数量不匹配: {orig_code} → {trans_code}")


def _check_numbers(original: str, translated: str, warnings: List[str]):
    """检测数字是否被意外修改"""
    # 提取所有纯数字（至少3位，排除年份和短数字）
    orig_nums = set(re.findall(r'\b\d{3,}\b', original))
    trans_nums = set(re.findall(r'\b\d{3,}\b', translated))

    missing = orig_nums - trans_nums
    added = trans_nums - orig_nums

    if len(missing) > 2:
        warnings.append(f"译文中丢失{len(missing)}个数字")
    if len(added) > 2 and len(orig_nums) > 0:
        warnings.append(f"译文中新增{len(added)}个数字")


def _check_tokens(original: str, translated: str, warnings: List[str]):
    """检测不应被翻译的特殊 token"""
    # 邮箱
    orig_emails = set(re.findall(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', original))
    trans_emails = set(re.findall(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', translated))
    if orig_emails != trans_emails:
        warnings.append("邮箱地址被修改")

    # URL
    orig_urls = set(re.findall(r'https?://[^\s<>"]+', original))
    trans_urls = set(re.findall(r'https?://[^\s<>"]+', translated))
    if orig_urls != trans_urls:
        warnings.append("URL被修改")
