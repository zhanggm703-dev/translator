# Organization: zhanggaoming
"""PDF 解析器：提取文本 → 逐页翻译 → 生成【单独译文 PDF】。

输出形式：每页原文提取后翻译，写入一份新的纯译文 PDF（A4，自动换行分页）。
- 无可用文本（扫描件/图片 PDF）时抛异常，明确失败，不返回原文冒充译文。
- CJK 目标语言使用 reportlab 内置 CID 字体（无需额外 ttf）。
"""
from typing import List, Callable
from loguru import logger

try:
    from PyPDF2 import PdfReader
    HAS_PDF = True
except ImportError:
    HAS_PDF = False

try:
    from reportlab.pdfgen import canvas
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    HAS_REPORTLAB = True
except ImportError:
    HAS_REPORTLAB = False


def extract_pdf_texts(filepath: str) -> List[str]:
    """从 PDF 提取每页文本列表。"""
    if not HAS_PDF:
        return []
    try:
        reader = PdfReader(filepath)
        texts = []
        for page in reader.pages:
            t = page.extract_text()
            if t and t.strip():
                texts.append(t.strip())
        return texts
    except Exception as e:
        logger.warning(f"PDF 文本提取失败: {e}")
        return []


def _pick_font(target_lang: str):
    """按目标语言选字体：返回 (fontname, is_cjk, margin)。"""
    t = (target_lang or "").lower()
    if any(k in t for k in ("chinese", "zh", "中文", "simplified", "traditional", "简", "繁")):
        return "STSong-Light", True, 40
    if any(k in t for k in ("japanese", "ja", "jp", "日")):
        return "HeiseiKakuGo-W5", True, 40
    return "Helvetica", False, 40


def _wrap(text: str, chars_per_line: int) -> List[str]:
    lines = []
    for para in str(text).split("\n"):
        if not para:
            lines.append("")
            continue
        i = 0
        while i < len(para):
            lines.append(para[i:i + chars_per_line])
            i += chars_per_line
    return lines


def translate_pdf(
    input_path: str,
    output_path: str,
    translate_fn: Callable[[str, str], str],
    target_lang: str,
    source_lang: str = "auto",
    on_progress: Callable = None,
) -> int:
    """翻译 PDF 并生成纯译文 PDF，返回翻译的页数。

    无可提取文本（扫描件）→ 抛异常（任务应失败，不返回原文）。
    """
    if not HAS_PDF:
        raise Exception("PyPDF2 未安装，PDF 翻译不可用")
    if not HAS_REPORTLAB:
        raise Exception("reportlab 未安装，PDF 译文输出不可用")

    reader = PdfReader(input_path)
    total = len(reader.pages)

    # 逐页提取（保留非空页）
    pages_text = []
    for page in reader.pages:
        try:
            t = page.extract_text()
        except Exception:
            t = ""
        if t and t.strip():
            pages_text.append(t.strip())

    if not pages_text:
        raise Exception(
            "PDF 无可提取文本（可能是扫描件/图片 PDF），暂不支持自动翻译；"
            "请提供可直接选中文本的 PDF，或先对文档做 OCR 后再翻译"
        )

    fontname, is_cjk, margin = _pick_font(target_lang)
    if is_cjk:
        try:
            pdfmetrics.registerFont(UnicodeCIDFont(fontname))
        except Exception as e:
            raise Exception(f"PDF 字体注册失败({fontname}): {e}")

    W, H = A4
    fontsize = 10
    line_h = 14
    char_w = fontsize if is_cjk else fontsize * 0.5
    chars_per_line = max(10, int((W - 2 * margin) / char_w))

    c = canvas.Canvas(output_path, pagesize=A4)
    y = H - margin
    count = 0
    n_pages = len(pages_text)

    for idx, text in enumerate(pages_text):
        translated = translate_fn(text, target_lang)
        if not translated:
            translated = ""  # 空白页也输出空页，避免丢失页序
        c.setFont(fontname, fontsize)
        for line in _wrap(translated, chars_per_line):
            if y < margin:
                c.showPage()
                c.setFont(fontname, fontsize)
                y = H - margin
            c.drawString(margin, y, line)
            y -= line_h
        c.showPage()
        y = H - margin
        count += 1
        if on_progress and total > 0:
            on_progress(idx + 1, total, "PDF翻译中")

    c.save()
    logger.info(f"[PDF] 译文 PDF 生成完成: {count}/{total} 页 -> {output_path}")
    return count
