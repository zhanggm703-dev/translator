# Organization: zhanggaoming
"""Word 文档翻译：格式保留 + 字号自适应 + 字体兼容修正"""
from docx import Document
from docx.text.paragraph import Paragraph
from docx.oxml.ns import qn
from docx.shared import Pt
from services.translator import batch_translate, should_translate, _build_doc_context
from loguru import logger
from document_processors.dom import TextNode, BaseDocumentProcessor


_FONT_FALLBACK_JA = {"宋体": "MS Gothic", "SimSun": "MS Gothic", "微软雅黑": "Meiryo UI", "Microsoft YaHei": "Meiryo UI", "黑体": "MS Gothic", "SimHei": "MS Gothic", "等线": "Meiryo UI"}
_FONT_FALLBACK_ZH = {"MS Gothic": "宋体", "MS PGothic": "宋体", "Meiryo": "微软雅黑", "Meiryo UI": "微软雅黑", "游ゴシック": "微软雅黑", "Yu Gothic": "微软雅黑"}


def _visual_width(text: str) -> float:
    return sum(2.0 if ord(c) > 127 else 1.0 for c in text)


def _fix_font_for_language(run, target_lang: str, fix_stats: dict):
    font_name = run.font.name
    if not font_name:
        return
    tl = target_lang.lower() if target_lang else ""
    if tl in ("japanese", "日文", "日语", "日本語"):
        fallback = _FONT_FALLBACK_JA
    elif tl in ("chinese", "中文", "汉语", "简体中文", "繁體中文"):
        fallback = _FONT_FALLBACK_ZH
    else:
        return
    for old, new in fallback.items():
        if old.lower() in font_name.lower():
            run.font.name = new
            fix_stats["font_replaced"] = fix_stats.get("font_replaced", 0) + 1
            return


def _match_font_size(para, original: str, translated: str, fix_stats: dict):
    src_w = _visual_width(original)
    tgt_w = _visual_width(translated)
    if src_w <= 0 or tgt_w <= 0:
        return
    ratio = tgt_w / src_w
    if ratio <= 1.15:
        return
    scale = max(0.5, 1.0 / ratio)
    for run in para.runs:
        if run.font.size is None:
            continue
        old_size = run.font.size
        new_size = max(Pt(6), int(old_size * scale))
        if new_size != old_size:
            run.font.size = new_size
            fix_stats["font_size_adjusted"] = fix_stats.get("font_size_adjusted", 0) + 1


def _replace_paragraph_text(para, original: str, translated: str, target_lang: str, fix_stats: dict):
    if not para.runs:
        para.text = translated
        return
    if len(para.runs) == 1:
        para.runs[0].text = translated
        _fix_font_for_language(para.runs[0], target_lang, fix_stats)
    else:
        run_lengths = [len(run.text) for run in para.runs]
        total_len = sum(run_lengths)
        if total_len == 0:
            para.runs[0].text = translated
            for i in range(1, len(para.runs)):
                para.runs[i].text = ""
        else:
            remaining = translated
            for i, run in enumerate(para.runs):
                if i == len(para.runs) - 1:
                    run.text = remaining
                else:
                    chars = max(1, int(len(translated) * run_lengths[i] / total_len))
                    split = _find_split_point(remaining, chars)
                    run.text = remaining[:split]
                    remaining = remaining[split:]
        for run in para.runs:
            _fix_font_for_language(run, target_lang, fix_stats)
    _match_font_size(para, original, translated, fix_stats)


def _find_split_point(text: str, target_pos: int) -> int:
    if target_pos >= len(text):
        return len(text)
    if ord(text[target_pos]) > 127:
        return target_pos
    for offset in range(min(10, target_pos)):
        if target_pos + offset < len(text) and text[target_pos + offset] == ' ':
            return target_pos + offset + 1
        if target_pos - offset >= 0 and text[target_pos - offset] == ' ':
            return target_pos - offset
    return target_pos


def _replace_cell_text(cell, original: str, translated: str, target_lang: str, fix_stats: dict):
    """兼容旧节点：仅在整个单元格确实只有一段时使用。

    多段落单元格由 _extract_nodes 按段落建立节点，不能把其他段落清空。
    """
    if cell.paragraphs:
        _replace_paragraph_text(cell.paragraphs[0], original, translated, target_lang, fix_stats)


# ═══════════════════════════════════════════
# WordProcessor
# ═══════════════════════════════════════════

class WordProcessor(BaseDocumentProcessor):
    doc_type = "docx"

    def __init__(self):
        self._target_lang = ""
        self._nodes = []

    def _load_document(self, input_path: str):
        try:
            return Document(input_path)
        except Exception as e:
            logger.error(f"无法打开 Word 文件: {e}")
            raise Exception(f"Word 文件读取失败: {e}")

    def _extract_nodes(self, doc) -> list:
        self._nodes = []

        for i, para in enumerate(doc.paragraphs):
            text = para.text
            if text.strip() and should_translate(text, self._target_lang):
                node = TextNode(
                    id=f"p{i}", text=text, node_type="run",
                    parent_type="paragraph",
                    extra={"type": "paragraph", "ref": para, "idx": i},
                )
                self._nodes.append(node)

        for ti, table in enumerate(doc.tables):
            for ri, row in enumerate(table.rows):
                for ci, cell in enumerate(row.cells):
                    # 一个单元格可能包含多个段落，逐段建立节点，避免回写时覆盖内容。
                    for pi, para in enumerate(cell.paragraphs):
                        text = para.text
                        if not text.strip() or not should_translate(text, self._target_lang):
                            continue
                        node = TextNode(
                            id=f"t{ti}r{ri}c{ci}p{pi}", text=text,
                            node_type="paragraph", parent_type="table",
                            extra={"type": "cell_paragraph", "ref": para, "idx": (ti, ri, ci, pi)},
                        )
                        self._nodes.append(node)

        for sec_idx, section in enumerate(doc.sections):
            for hf_type, hf in [("header", section.header), ("footer", section.footer)]:
                if hf is None:
                    continue
                for pi, para in enumerate(hf.paragraphs):
                    text = para.text
                    if text.strip() and should_translate(text, self._target_lang):
                        node = TextNode(
                            id=f"hf{sec_idx}{hf_type[0]}{pi}", text=text,
                            node_type="run", parent_type="header_footer",
                            extra={"type": "hf", "section_idx": sec_idx,
                                   "hf_type": hf_type, "pi": pi},
                        )
                        self._nodes.append(node)

        # python-docx 默认不暴露文本框（w:txbxContent）中的段落。
        # 通过底层 XML 构造 Paragraph，仍沿用同一套 run 样式回写逻辑。
        containers = [doc.element.body]
        for section in doc.sections:
            containers.extend([section.header._element, section.footer._element])
        textbox_index = 0
        for container in containers:
            for textbox in container.iter(qn("w:txbxContent")):
                for para_element in textbox.iter(qn("w:p")):
                    para = Paragraph(para_element, textbox)
                    text = para.text
                    if text.strip() and should_translate(text, self._target_lang):
                        self._nodes.append(TextNode(
                            id=f"tb{textbox_index}", text=text,
                            node_type="textbox", parent_type="textbox",
                            extra={"type": "textbox", "ref": para},
                        ))
                        textbox_index += 1

        return self._nodes

    def _restore_nodes(self, doc, nodes: list, fix_stats: dict):
        for node in nodes:
            if not node.translated:
                continue
            extra = node.extra
            if extra["type"] == "paragraph":
                para = extra["ref"]
                _replace_paragraph_text(para, node.text, node.translated,
                                        self._target_lang, fix_stats)
            elif extra["type"] == "cell_paragraph":
                _replace_paragraph_text(extra["ref"], node.text, node.translated,
                                        self._target_lang, fix_stats)
            elif extra["type"] == "cell":
                cell = extra["ref"]
                _replace_cell_text(cell, node.text, node.translated,
                                   self._target_lang, fix_stats)
            elif extra["type"] == "textbox":
                _replace_paragraph_text(extra["ref"], node.text, node.translated,
                                        self._target_lang, fix_stats)
            elif extra["type"] == "hf":
                for sec in doc.sections:
                    hf = getattr(sec, extra["hf_type"])
                    if hf and extra["pi"] < len(hf.paragraphs):
                        _replace_paragraph_text(
                            hf.paragraphs[extra["pi"]], node.text,
                            node.translated, self._target_lang, fix_stats
                        )
                        break

    def _save_document(self, doc, output_path: str):
        doc.save(output_path)

    def _get_structure_meta(self, doc) -> dict:
        return {
            "paragraph_count": len(doc.paragraphs),
            "table_count": len(doc.tables),
            "section_count": len(doc.sections),
        }

    def translate(self, input_path, output_path, source_lang, target_lang, **kwargs):
        self._target_lang = target_lang
        result = super().translate(input_path, output_path, source_lang, target_lang, **kwargs)

        # 翻译格式元素：脚注/尾注/批注
        doc = self._load_document(output_path)
        try:
            from services.format_elements import translate_footnotes, translate_endnotes, translate_comments
            from services.translator import translate as _t

            def _fn(text, tl):
                return _t(text, tl, source_lang)

            fn_count = translate_footnotes(doc, _fn, target_lang)
            en_count = translate_endnotes(doc, _fn, target_lang)
            cm_count = translate_comments(doc, _fn, target_lang)
            if fn_count or en_count or cm_count:
                logger.info(
                    f"[Word] 格式元素翻译: 脚注{fn_count} 尾注{en_count} 批注{cm_count}"
                )
                result["footnotes"] = fn_count
                result["endnotes"] = en_count
                result["comments"] = cm_count
            doc.save(output_path)
        except Exception as e:
            logger.debug(f"[Word] 格式元素翻译跳过: {e}")

        return result


# ═══════════════════════════════════════════
# 向后兼容
# ═══════════════════════════════════════════

def translate_docx(input_path, output_path, source_lang, target_lang,
                   check_paused=None, on_progress=None, cancel_event=None,
                   user_id=None, task_id=None, on_stage=None):
    processor = WordProcessor()
    return processor.translate(
        input_path, output_path, source_lang, target_lang,
        check_paused=check_paused,
        on_progress=on_progress,
        cancel_event=cancel_event,
        user_id=user_id,
        task_id=task_id,
        on_stage=on_stage,
    )
