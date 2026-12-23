# Organization: zhanggaoming
"""Word/PPT 格式元素翻译：脚注、尾注、批注、备注

python-docx 不直接暴露这些元素，通过 XML 级别操作。
"""
from typing import List, Tuple, Optional
from lxml import etree
from loguru import logger


# ── Word 脚注/尾注 ──

def _get_footnotes_part(doc):
    """获取脚注 XML part"""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    try:
        return doc.part.related_parts[RT.FOOTNOTES]
    except (KeyError, AttributeError):
        return None


def _get_endnotes_part(doc):
    """获取尾注 XML part"""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    try:
        return doc.part.related_parts[RT.ENDNOTES]
    except (KeyError, AttributeError):
        return None


def _get_comments_part(doc):
    """获取批注 XML part"""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    try:
        return doc.part.related_parts[RT.COMMENTS]
    except (KeyError, AttributeError):
        return None


def _extract_texts_from_xml_part(part, tag: str) -> List[Tuple[str, etree._Element]]:
    """从 XML part 中提取指定标签的文本节点。

    返回 [(text, element), ...]，element 可用于回写。
    """
    if part is None:
        return []
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    root = etree.fromstring(part.blob)
    results = []
    for elem in root.iter(f"{{{ns['w']}}}{tag}"):
        text = "".join(elem.itertext()).strip()
        if text:
            results.append((text, elem))
    return results


def translate_footnotes(doc, translate_fn, target_lang: str) -> int:
    """翻译 Word 文档中的脚注文本。

    translate_fn(text, target_lang) → translated_text
    返回翻译的脚注数量。
    """
    part = _get_footnotes_part(doc)
    items = _extract_texts_from_xml_part(part, "t")
    if not items:
        return 0

    count = 0
    for text, elem in items:
        if len(text) < 2:
            continue
        try:
            translated = translate_fn(text, target_lang)
            if translated and translated != text:
                _replace_element_text(elem, translated)
                count += 1
        except Exception as e:
            logger.debug(f"[Word] 脚注翻译失败: {e}")

    if count:
        part._blob = etree.tostring(etree.fromstring(part.blob), xml_declaration=True, encoding="UTF-8", standalone=True)
    return count


def translate_endnotes(doc, translate_fn, target_lang: str) -> int:
    """翻译 Word 文档中的尾注文本。"""
    part = _get_endnotes_part(doc)
    items = _extract_texts_from_xml_part(part, "t")
    if not items:
        return 0

    count = 0
    for text, elem in items:
        if len(text) < 2:
            continue
        try:
            translated = translate_fn(text, target_lang)
            if translated and translated != text:
                _replace_element_text(elem, translated)
                count += 1
        except Exception as e:
            logger.debug(f"[Word] 尾注翻译失败: {e}")

    if count:
        part._blob = etree.tostring(etree.fromstring(part.blob), xml_declaration=True, encoding="UTF-8", standalone=True)
    return count


def translate_comments(doc, translate_fn, target_lang: str) -> int:
    """翻译 Word 文档中的批注文本。"""
    part = _get_comments_part(doc)
    items = _extract_texts_from_xml_part(part, "t")
    if not items:
        return 0

    count = 0
    for text, elem in items:
        if len(text) < 2:
            continue
        try:
            translated = translate_fn(text, target_lang)
            if translated and translated != text:
                _replace_element_text(elem, translated)
                count += 1
        except Exception as e:
            logger.debug(f"[Word] 批注翻译失败: {e}")

    if count:
        part._blob = etree.tostring(etree.fromstring(part.blob), xml_declaration=True, encoding="UTF-8", standalone=True)
    return count


def _replace_element_text(elem: etree._Element, new_text: str):
    """替换 XML 元素中的所有文本节点内容（保留第一个文本节点，清空其余）。"""
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    texts = elem.findall(f".//{{{ns['w']}}}t")
    if texts:
        texts[0].text = new_text
        for t in texts[1:]:
            t.text = ""


# ── PPT 演讲者备注 ──

def translate_notes(prs, translate_fn, target_lang: str) -> int:
    """翻译 PPT 每页的演讲者备注。"""
    count = 0
    for slide in prs.slides:
        try:
            notes = slide.notes_slide
            tf = notes.notes_text_frame
            for para in tf.paragraphs:
                text = para.text.strip()
                if not text or len(text) < 2:
                    continue
                try:
                    translated = translate_fn(text, target_lang)
                    if translated and translated != text:
                        # 替换第一个 run 的文本，清空其余
                        if para.runs:
                            para.runs[0].text = translated
                            for r in para.runs[1:]:
                                r.text = ""
                        count += 1
                except Exception as e:
                    logger.debug(f"[PPT] 备注翻译失败: {e}")
        except Exception:
            pass  # 该页无备注
    return count
