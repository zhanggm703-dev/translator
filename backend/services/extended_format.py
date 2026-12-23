# Organization: zhanggaoming
"""格式元素扩展：Word TOC/书签/域 + Excel 图表文字"""
from loguru import logger


# ═══════════════════════════════════════════
# Word TOC / 书签 / 域
# ═══════════════════════════════════════════

def translate_toc_bookmarks(doc, translate_fn, target_lang: str) -> int:
    """翻译 Word 中的目录(TOC)和书签文本。

    TOC 字段在 Word XML 中以 <w:instrText> 存储，
    书签文本在段落中。
    返回翻译条目数。
    """
    count = 0
    try:
        from lxml import etree
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}

        # 通过 XML 遍历所有段落
        body = doc.element.body

        for para in body.iter(f"{{{ns['w']}}}p"):
            # 检查域代码（TOC = TOC, HYPERLINK 等）
            instr_texts = para.findall(f".//{{{ns['w']}}}instrText")
            for it in instr_texts:
                if it.text and ("TOC" in it.text.upper() or "HYPERLINK" in it.text.upper()):
                    # TOC/HYPERLINK 域 — 通常不需要翻译显示文本
                    pass

            # 翻译普通文本中的书签引用
            runs = para.findall(f".//{{{ns['w']}}}r")
            for run in runs:
                texts = run.findall(f".//{{{ns['w']}}}t")
                for t in texts:
                    if t.text and len(t.text.strip()) > 2:
                        try:
                            translated = translate_fn(t.text.strip(), target_lang)
                            if translated and translated != t.text:
                                t.text = translated
                                count += 1
                        except Exception:
                            pass
    except Exception as e:
        logger.debug(f"[Word TOC] 翻译跳过: {e}")

    return count


# ═══════════════════════════════════════════
# Excel 图表文字
# ═══════════════════════════════════════════

def translate_chart_texts(wb, translate_fn, target_lang: str) -> int:
    """翻译 Excel 工作簿中所有图表的标题和轴标签。

    返回翻译条目数。
    """
    count = 0
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            for chart in ws._charts:
                # 图表标题
                if chart.title and chart.title != "None":
                    try:
                        translated = translate_fn(str(chart.title), target_lang)
                        if translated:
                            chart.title = translated
                            count += 1
                    except Exception:
                        pass

                # 轴标签
                try:
                    from openpyxl.chart import Series
                    for series in chart.series:
                        if hasattr(series, 'title') and series.title and str(series.title) != "None":
                            translated = translate_fn(str(series.title), target_lang)
                            if translated:
                                series.title = translated
                                count += 1
                except Exception:
                    pass
    except Exception as e:
        logger.debug(f"[Excel Chart] 图表翻译跳过: {e}")

    return count
