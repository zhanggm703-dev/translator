# Organization: zhanggaoming
"""PPT 文档翻译：格式保留 + 字号自适应 + 字体兼容修正"""
from pptx import Presentation
from pptx.shapes.group import GroupShape
from pptx.util import Pt
from services.translator import batch_translate, should_translate, _build_doc_context
from loguru import logger
from document_processors.dom import TextNode, BaseDocumentProcessor


_FONT_FALLBACK_JA = {
    "宋体": "MS Gothic", "SimSun": "MS Gothic",
    "微软雅黑": "Meiryo UI", "Microsoft YaHei": "Meiryo UI",
    "黑体": "MS Gothic", "SimHei": "MS Gothic",
    "等线": "Meiryo UI",
}
_FONT_FALLBACK_ZH = {
    "MS Gothic": "宋体", "MS PGothic": "宋体",
    "Meiryo": "微软雅黑", "Meiryo UI": "微软雅黑",
    "游ゴシック": "微软雅黑", "Yu Gothic": "微软雅黑",
}


def _visual_width(text: str) -> float:
    return sum(2.0 if ord(c) > 127 else 1.0 for c in text)


def _fix_font_for_language(run, target_lang: str, fix_stats: dict) -> bool:
    font_name = run.font.name
    if not font_name:
        return False
    tl = target_lang.lower() if target_lang else ""
    if tl in ("japanese", "日文", "日语", "日本語"):
        fallback = _FONT_FALLBACK_JA
    elif tl in ("chinese", "中文", "汉语", "简体中文", "繁體中文"):
        fallback = _FONT_FALLBACK_ZH
    else:
        return False
    for old, new in fallback.items():
        if old.lower() in font_name.lower():
            run.font.name = new
            fix_stats["font_replaced"] = fix_stats.get("font_replaced", 0) + 1
            return True
    return False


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


def _safe_replace_paragraph_text(para, original: str, translated: str, target_lang: str, fix_stats: dict):
    if not para.runs:
        para.add_run().text = translated
        return

    run_lengths = [len(run.text) for run in para.runs]
    total_len = sum(run_lengths)

    if total_len == 0 or len(para.runs) == 1:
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


def _safe_replace_cell_text(cell, original: str, translated: str, target_lang: str, fix_stats: dict):
    paragraphs = cell.text_frame.paragraphs
    if not paragraphs:
        p = cell.text_frame.add_paragraph()
        p.add_run().text = translated
        return
    _safe_replace_paragraph_text(paragraphs[0], original, translated, target_lang, fix_stats)
    for para in paragraphs[1:]:
        for run in para.runs:
            run.text = ""


def _collect_shapes_to_translate(shape, slide_idx, target_lang, uid_counter) -> list:
    """递归收集 shape 中需要翻译的文本，返回 (slide_idx, shape, para_or_cell, text, uid) 列表"""
    results = []
    if shape.has_text_frame:
        for para in shape.text_frame.paragraphs:
            text = para.text.strip()
            if text and should_translate(text, target_lang):
                uid = f"__uid{uid_counter[0]}__"
                uid_counter[0] += 1
                results.append((slide_idx, shape, para, text, uid))
    if shape.has_table:
        for row in shape.table.rows:
            for cell in row.cells:
                # 一个 PPT 表格单元格也可能有多个段落，逐段处理，避免只回写第一段。
                for para in cell.text_frame.paragraphs:
                    text = para.text
                    if text.strip() and should_translate(text, target_lang):
                        uid = f"__uid{uid_counter[0]}__"
                        uid_counter[0] += 1
                        results.append((slide_idx, None, para, text, uid))
    if shape.has_chart:
        # python-pptx 不会把图表标题和坐标轴标题作为普通 shape 文本暴露。
        # 单独收集这些段落，避免图表翻译后仍残留原语言。
        chart = shape.chart
        chart_paragraphs = []
        try:
            if chart.has_title:
                chart_paragraphs.extend(chart.chart_title.text_frame.paragraphs)
        except Exception:
            pass
        for axis_name in ("category_axis", "value_axis", "series_axis"):
            try:
                axis = getattr(chart, axis_name)
                if axis.has_title:
                    chart_paragraphs.extend(axis.axis_title.text_frame.paragraphs)
            except Exception:
                pass
        for para in chart_paragraphs:
            text = para.text
            if text.strip() and should_translate(text, target_lang):
                uid = f"__uid{uid_counter[0]}__"
                uid_counter[0] += 1
                results.append((slide_idx, shape, para, text, uid))
    if isinstance(shape, GroupShape):
        for child in shape.shapes:
            results.extend(_collect_shapes_to_translate(child, slide_idx, target_lang, uid_counter))
    return results


# ═══════════════════════════════════════════
# PPTProcessor — 基于 BaseDocumentProcessor
# ═══════════════════════════════════════════

class PPTProcessor(BaseDocumentProcessor):
    doc_type = "pptx"

    def __init__(self):
        self._target_lang = ""
        self._shapes_map = []  # 原始形状引用，用于回填

    def _load_document(self, input_path: str):
        try:
            return Presentation(input_path)
        except Exception as e:
            logger.error(f"无法打开 PPTX 文件: {e}")
            raise Exception(f"PPTX 文件读取失败: {e}")

    def _extract_nodes(self, doc) -> list:
        prs = doc
        slides = list(prs.slides)

        # 大文档（4+ slides）用并行提取
        if len(slides) >= 4:
            try:
                from services.parallel_extract import parallel_extract_pptx
                self._shapes_map = parallel_extract_pptx(prs, self._target_lang)
                return self._shapes_map
            except Exception as e:
                logger.debug(f"[PPT] 并行提取失败，回退顺序: {e}")

        # 小文档顺序提取
        self._shapes_map = []
        uid_counter = [0]
        for slide_idx, slide in enumerate(slides):
            for shape in slide.shapes:
                entries = _collect_shapes_to_translate(
                    shape, slide_idx, self._target_lang, uid_counter
                )
                for slide_idx2, shape_obj, para_or_cell, text, uid in entries:
                    node = TextNode(
                        id=uid, text=text,
                        node_type="cell" if shape_obj is None else "shape_text",
                        slide_idx=slide_idx2,
                        extra={
                            "shape": shape_obj,
                            "para_or_cell": para_or_cell,
                            "is_cell": shape_obj is None,
                        },
                    )
                    self._shapes_map.append(node)
        return self._shapes_map

    def _restore_nodes(self, doc, nodes: list, fix_stats: dict):
        overflow_fixed = 0
        overflow_checked = set()  # 防止同一个 shape 重复检测

        for node in nodes:
            if not node.translated:
                continue
            extra = node.extra
            shape = extra.get("shape")
            para = extra.get("para_or_cell")

            if extra.get("is_cell"):
                _safe_replace_paragraph_text(
                    para, node.text, node.translated,
                    self._target_lang, fix_stats
                )
            else:
                _safe_replace_paragraph_text(
                    para, node.text, node.translated,
                    self._target_lang, fix_stats
                )

                # ── 溢出检测 + 自动修复 ──
                if shape is not None and shape.has_text_frame and id(shape) not in overflow_checked:
                    overflow_checked.add(id(shape))
                    try:
                        # 取第一个有字号的 run 作为参考
                        font_size = 0
                        for p in shape.text_frame.paragraphs:
                            for r in p.runs:
                                if r.font.size:
                                    font_size = r.font.size.pt
                                    break
                            if font_size:
                                break
                        if font_size <= 0:
                            font_size = 12

                        from layout.overflow import detect_overflow, auto_fix_overflow, apply_fix
                        full_text = shape.text_frame.text
                        info = detect_overflow(shape, full_text, font_size)
                        if info["overflow"]:
                            fix = auto_fix_overflow(shape, full_text, font_size)
                            if apply_fix(shape, fix):
                                overflow_fixed += 1
                    except Exception as e:
                        logger.debug(f"[PPT] 溢出检测跳过: {e}")

        if overflow_fixed:
            logger.info(f"[PPT] 溢出自动修复: {overflow_fixed} 处")
            fix_stats["overflow_fixed"] = overflow_fixed

        # ── OCR 图片翻译 ──
        self._process_images(doc, fix_stats)

    def _process_images(self, prs, fix_stats: dict):
        """遍历幻灯片中的图片，OCR 提取文字 → 翻译 → 回填"""
        from pptx.enum.shapes import MSO_SHAPE_TYPE

        def _translate_fn(text, target_lang):
            from services.translator import translate
            return translate(text, target_lang, "auto")

        ocr_count = 0
        for slide in prs.slides:
            for shape in list(slide.shapes):
                if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
                    continue
                try:
                    image_blob = shape.image.blob
                    if not image_blob or len(image_blob) < 100:
                        continue

                    from services.ocr import translate_image
                    new_blob, items = translate_image(
                        image_blob, self._target_lang, _translate_fn
                    )
                    if items == 0 or new_blob == image_blob:
                        continue

                    # 用翻译后的图片替换原图
                    import io
                    from pptx.util import Inches, Pt
                    left, top = shape.left, shape.top
                    width, height = shape.width, shape.height
                    pic = slide.shapes.add_picture(
                        io.BytesIO(new_blob), left, top, width, height
                    )
                    # 删除原图 shape
                    sp = shape._element
                    sp.getparent().remove(sp)
                    ocr_count += items
                except Exception as e:
                    logger.debug(f"[PPT OCR] 图片处理跳过: {e}")

        if ocr_count:
            logger.info(f"[PPT OCR] 图片翻译完成: {ocr_count} 个文字块")
            fix_stats["ocr_items"] = ocr_count

    def _save_document(self, doc, output_path: str):
        doc.save(output_path)

    def _get_structure_meta(self, doc) -> dict:
        prs = doc
        shapes_count = sum(len(slide.shapes) for slide in prs.slides)
        return {
            "slide_count": len(prs.slides),
            "shape_count": shapes_count,
        }

    def translate(self, input_path, output_path, source_lang, target_lang, **kwargs):
        self._target_lang = target_lang

        fix_stats = {"font_replaced": 0, "font_size_adjusted": 0}
        on_progress = kwargs.get("on_progress")
        check_paused = kwargs.get("check_paused")
        cancel_event = kwargs.get("cancel_event")
        on_stage = kwargs.get("on_stage")

        # 加载 + 提取
        if on_stage: on_stage("parsing")
        doc = self._load_document(input_path)
        nodes = self._extract_nodes(doc)
        if not nodes:
            self._save_document(doc, output_path)
            return fix_stats

        # ── 逐条翻译（不用 batch，保证小模型不窜位）──
        from services.translator import translate as _translate
        if on_stage: on_stage("translating")
        total = len(nodes)
        failed_nodes = []
        for i, node in enumerate(nodes):
            if check_paused: check_paused()
            if cancel_event and cancel_event.is_set():
                raise Exception("任务已取消")
            try:
                node.translated = _translate(
                    node.text, target_lang, source_lang,
                    cancel_event=cancel_event
                )
            except Exception as exc:
                logger.exception("PPT 文本节点翻译失败: node_id=%s, text=%s", node.id, node.text[:120])
                failed_nodes.append({"id": node.id, "text": node.text[:120], "error": str(exc)})
                node.translated = node.text
            if on_progress and total > 0:
                on_progress(i + 1, total, f"翻译中... {i+1}/{total}")

        if failed_nodes:
            raise RuntimeError(f"PPT 翻译失败：{len(failed_nodes)}/{total} 个文本节点未成功翻译")

        # 回填 + 溢出修复
        if on_stage: on_stage("restoring")
        self._restore_nodes(doc, nodes, fix_stats)
        self._process_images(doc, fix_stats)
        self._save_document(doc, output_path)

        # 校验
        if on_stage: on_stage("validating")
        try:
            from layout import validate_document
            quality = validate_document(input_path, output_path, self.doc_type)
            fix_stats["quality_score"] = quality.get("score", 100)
        except Exception:
            pass

        # 备注
        prs_out = self._load_document(output_path)
        try:
            from services.format_elements import translate_notes
            notes_count = translate_notes(prs_out, _translate, target_lang)
            if notes_count:
                fix_stats["notes_translated"] = notes_count
                prs_out.save(output_path)
        except Exception:
            pass

        logger.info(
            f"[pptx] 翻译完成: {len(nodes)} 条 | "
            f"字体替换 {fix_stats['font_replaced']} 处, "
            f"字号调整 {fix_stats['font_size_adjusted']} 处"
        )
        return fix_stats


# ═══════════════════════════════════════════
# 向后兼容：保留旧接口
# ═══════════════════════════════════════════

def translate_pptx(input_path, output_path, source_lang, target_lang,
                   check_paused=None, on_progress=None, cancel_event=None,
                   user_id=None, task_id=None, on_stage=None):
    processor = PPTProcessor()
    return processor.translate(
        input_path, output_path, source_lang, target_lang,
        check_paused=check_paused,
        on_progress=on_progress,
        cancel_event=cancel_event,
        user_id=user_id,
        task_id=task_id,
        on_stage=on_stage,
    )
