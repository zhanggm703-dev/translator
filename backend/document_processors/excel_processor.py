# Organization: zhanggaoming
"""Excel 文档翻译：保留数据类型 + 公式保护 + 翻译后自动列宽"""
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from services.translator import batch_translate, should_translate, _build_doc_context
from loguru import logger
from datetime import datetime, date
from document_processors.dom import TextNode, BaseDocumentProcessor


def _cell_display_text(cell) -> str:
    if cell.value is None:
        return ""
    if isinstance(cell.value, str):
        if cell.value.startswith("="):
            return ""
        return cell.value.strip()
    try:
        return str(cell.value).strip()
    except Exception:
        return ""


def _set_cell_value(cell, original, translated: str):
    if isinstance(cell.value, (int, float)):
        try:
            cell.value = float(translated) if '.' in translated else int(translated)
            return
        except (ValueError, TypeError):
            pass
    if isinstance(cell.value, (datetime, date)):
        try:
            cell.value = datetime.fromisoformat(translated) if 'T' in translated else translated
        except (ValueError, TypeError):
            cell.value = translated
        return
    cell.value = translated


def _auto_fit_columns(ws):
    for col_cells in ws.columns:
        max_len = 0
        col_letter = None
        for cell in col_cells:
            if col_letter is None and cell.column:
                col_letter = get_column_letter(cell.column)
            val = str(cell.value) if cell.value is not None else ""
            if not val:
                continue
            char_width = sum(2 if ord(c) > 127 else 1 for c in val)
            max_len = max(max_len, char_width)
        if col_letter and max_len > 0:
            ws.column_dimensions[col_letter].width = min(max(max_len + 2, 8), 60)


def _auto_fit_rows(wb):
    """翻译后调整行高：CJK 变长导致换行时自动增高"""
    from openpyxl.utils import get_column_letter as _gcl
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        for row in ws.iter_rows():
            max_lines = 1
            for cell in row:
                val = str(cell.value) if cell.value is not None else ""
                if not val:
                    continue
                lines = val.count('\n') + 1
                max_lines = max(max_lines, lines)
                # 估算列宽内折行
                cl = _gcl(cell.column)
                cw = ws.column_dimensions.get(cl)
                if cw and cw.width and cw.width > 0:
                    for line in val.split('\n'):
                        vw = sum(2 if ord(c) > 127 else 1 for c in line)
                        wpl = max(1, int(cw.width / 1.2))
                        wraps = max(1, (vw + wpl - 1) // wpl)
                        max_lines = max(max_lines, wraps)
            if max_lines > 1 and row[0].row:
                ws.row_dimensions[row[0].row].height = max(15, max_lines * 15 + 2)


# ═══════════════════════════════════════════
# ExcelProcessor
# ═══════════════════════════════════════════

class ExcelProcessor(BaseDocumentProcessor):
    doc_type = "xlsx"

    def __init__(self):
        self._target_lang = ""
        self._nodes = []
        self._merged_cells = {}

    def _load_document(self, input_path: str):
        try:
            # xlsm 必须保留 VBA 项目，否则保存后宏会被移除。
            keep_vba = input_path.lower().endswith('.xlsm')
            return load_workbook(input_path, data_only=False, keep_vba=keep_vba)
        except Exception as e:
            logger.error(f"无法打开 Excel 文件: {e}")
            raise Exception(f"Excel 文件读取失败: {e}")

    def _extract_nodes(self, doc) -> list:
        wb = doc
        self._nodes = []
        self._merged_cells = {}

        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            merged_ranges = list(ws.merged_cells.ranges)
            self._merged_cells[sheet_name] = [str(mr) for mr in merged_ranges]

            for row in ws.iter_rows():
                for cell in row:
                    text = _cell_display_text(cell)
                    if text and should_translate(text, self._target_lang):
                        node = TextNode(
                            id=f"{sheet_name}!{cell.coordinate}",
                            text=text,
                            node_type="cell",
                            parent_type="sheet",
                            sheet_name=sheet_name,
                            extra={
                                "cell": cell,
                                "coord": cell.coordinate,
                                "sheet_name": sheet_name,
                            },
                        )
                        self._nodes.append(node)

                    # 批注是独立文本，不属于单元格 value，单独翻译并保留作者信息。
                    if cell.comment and cell.comment.text and should_translate(cell.comment.text, self._target_lang):
                        self._nodes.append(TextNode(
                            id=f"{sheet_name}!{cell.coordinate}!comment",
                            text=cell.comment.text,
                            node_type="comment",
                            parent_type="cell_comment",
                            sheet_name=sheet_name,
                            extra={"type": "comment", "cell": cell},
                        ))

            # 页眉页脚中的 &[Page]、&[Date] 等占位符保持原样，只翻译普通文字。
            header_footer = ws.oddHeader
            for section_name in ("left", "center", "right"):
                section = getattr(header_footer, section_name)
                text = section.text or ""
                if text and should_translate(text, self._target_lang):
                    self._nodes.append(TextNode(
                        id=f"{sheet_name}!oddHeader!{section_name}", text=text,
                        node_type="header_footer", parent_type="worksheet",
                        sheet_name=sheet_name,
                        extra={"type": "header_footer", "ws": ws, "header": "oddHeader", "section": section_name},
                    ))
            footer = ws.oddFooter
            for section_name in ("left", "center", "right"):
                section = getattr(footer, section_name)
                text = section.text or ""
                if text and should_translate(text, self._target_lang):
                    self._nodes.append(TextNode(
                        id=f"{sheet_name}!oddFooter!{section_name}", text=text,
                        node_type="header_footer", parent_type="worksheet",
                        sheet_name=sheet_name,
                        extra={"type": "header_footer", "ws": ws, "header": "oddFooter", "section": section_name},
                    ))

        return self._nodes

    def _restore_nodes(self, doc, nodes: list, fix_stats: dict):
        for node in nodes:
            if not node.translated:
                continue
            if node.extra.get("type") == "comment":
                cell = node.extra["cell"]
                cell.comment.text = node.translated
            elif node.extra.get("type") == "header_footer":
                section = getattr(getattr(node.extra["ws"], node.extra["header"]), node.extra["section"])
                section.text = node.translated
            else:
                cell = node.extra["cell"]
                _set_cell_value(cell, node.text, node.translated)

        # 保持原有合并单元格结构：只处理左上角可写单元格，不拆分再合并。
        # 这样可以避免边框、填充、对齐和行列尺寸在回写过程中发生变化。
        wb = doc

        # 自动调整行高（翻译后文本变长）
        _auto_fit_rows(wb)
        fix_stats["row_height_adjusted"] = fix_stats.get("row_height_adjusted", 0)

    def _save_document(self, doc, output_path: str):
        doc.save(output_path)

    def _get_structure_meta(self, doc) -> dict:
        wb = doc
        return {
            "sheet_count": len(wb.sheetnames),
            "sheet_names": list(wb.sheetnames),
        }

    def translate(self, input_path, output_path, source_lang, target_lang, **kwargs):
        self._target_lang = target_lang
        return super().translate(input_path, output_path, source_lang, target_lang, **kwargs)


# ═══════════════════════════════════════════
# 向后兼容
# ═══════════════════════════════════════════

def translate_excel(
    input_path: str, output_path: str, source_lang: str, target_lang: str,
    check_paused=None, on_progress=None, cancel_event=None,
    user_id: int = None, task_id: str = None, on_stage=None,
):
    processor = ExcelProcessor()
    return processor.translate(
        input_path, output_path, source_lang, target_lang,
        check_paused=check_paused,
        on_progress=on_progress,
        cancel_event=cancel_event,
        user_id=user_id,
        task_id=task_id,
        on_stage=on_stage,
    )
