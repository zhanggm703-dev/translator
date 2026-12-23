# Organization: zhanggaoming
"""文档结构校验器：翻译前后对比，生成 Quality Score"""
from loguru import logger


def compare_pptx(input_path: str, output_path: str) -> dict:
    """对比 PPTX 翻译前后的结构差异。

    返回 {"score": float, "checks": dict, "warnings": list}
    """
    from pptx import Presentation
    warnings = []
    checks = {}

    try:
        prs_in = Presentation(input_path)
        prs_out = Presentation(output_path)
    except Exception as e:
        return {"score": 0, "error": str(e), "warnings": [], "checks": {}}

    score = 100.0

    # 1. Slide 数量
    s_in, s_out = len(prs_in.slides), len(prs_out.slides)
    checks["slide_count"] = {"input": s_in, "output": s_out, "match": s_in == s_out}
    if s_in != s_out:
        score -= 30
        warnings.append(f"Slide 数量不一致: {s_in} → {s_out}")

    # 2. 每页 Shape 数量
    shape_mismatches = 0
    for i, (sl_in, sl_out) in enumerate(zip(prs_in.slides, prs_out.slides)):
        n_in, n_out = len(sl_in.shapes), len(sl_out.shapes)
        if n_in != n_out:
            shape_mismatches += 1
            if shape_mismatches <= 3:
                warnings.append(f"Slide {i+1} Shape 数量: {n_in} → {n_out}")
    checks["shape_count_per_slide_match"] = shape_mismatches == 0
    if shape_mismatches > 0:
        score -= min(30, shape_mismatches * 5)

    # 3. 总文本量比例（不应差太多）
    def total_text_len(slides):
        total = 0
        for sl in slides:
            for sh in sl.shapes:
                if sh.has_text_frame:
                    for p in sh.text_frame.paragraphs:
                        total += len(p.text)
                if sh.has_table:
                    for row in sh.table.rows:
                        for cell in row.cells:
                            total += len(cell.text)
        return total

    text_in = total_text_len(prs_in.slides)
    text_out = total_text_len(prs_out.slides)
    checks["total_text_length"] = {"input": text_in, "output": text_out}
    if text_in > 0:
        ratio = text_out / text_in
        checks["text_ratio"] = round(ratio, 2)
        # CJK 翻译后长度可能在 0.6–2.0x 范围内
        if ratio < 0.3:
            score -= 20
            warnings.append(f"译文文本量异常少: {text_in} → {text_out} ({ratio:.1%})")
        elif ratio > 3.0:
            score -= 15
            warnings.append(f"译文文本量异常多: {text_in} → {text_out} ({ratio:.1%})")

    checks["warnings_count"] = len(warnings)
    score = max(0, min(100, score))

    if warnings:
        logger.warning(f"[Validator] PPTX 质量分={score:.0f}, 警告={len(warnings)}条")
    else:
        logger.info(f"[Validator] PPTX 质量分={score:.0f}, 无警告")

    return {"score": round(score, 1), "checks": checks, "warnings": warnings}


def compare_docx(input_path: str, output_path: str) -> dict:
    """对比 DOCX 翻译前后结构。"""
    from docx import Document
    warnings = []
    checks = {}

    try:
        doc_in = Document(input_path)
        doc_out = Document(output_path)
    except Exception as e:
        return {"score": 0, "error": str(e), "warnings": [], "checks": {}}

    score = 100.0

    # 段落数
    p_in, p_out = len(doc_in.paragraphs), len(doc_out.paragraphs)
    checks["paragraph_count"] = {"input": p_in, "output": p_out, "match": p_in == p_out}
    if p_in != p_out:
        score -= 20
        warnings.append(f"段落数不一致: {p_in} → {p_out}")

    # 表格数
    t_in, t_out = len(doc_in.tables), len(doc_out.tables)
    checks["table_count"] = {"input": t_in, "output": t_out, "match": t_in == t_out}
    if t_in != t_out:
        score -= 20
        warnings.append(f"表格数不一致: {t_in} → {t_out}")

    # 表格行列
    if t_in == t_out:
        row_mismatches = 0
        for i, (tbl_in, tbl_out) in enumerate(zip(doc_in.tables, doc_out.tables)):
            r_in, r_out = len(tbl_in.rows), len(tbl_out.rows)
            if r_in != r_out:
                row_mismatches += 1
        if row_mismatches:
            score -= min(20, row_mismatches * 10)
            warnings.append(f"{row_mismatches} 个表格行数不一致")

    checks["warnings_count"] = len(warnings)
    score = max(0, min(100, score))
    return {"score": round(score, 1), "checks": checks, "warnings": warnings}


def compare_xlsx(input_path: str, output_path: str) -> dict:
    """对比 XLSX 翻译前后结构。"""
    from openpyxl import load_workbook
    warnings = []
    checks = {}

    try:
        wb_in = load_workbook(input_path, data_only=True)
        wb_out = load_workbook(output_path, data_only=True)
    except Exception as e:
        return {"score": 0, "error": str(e), "warnings": [], "checks": {}}

    score = 100.0

    # Sheet 数
    s_in, s_out = len(wb_in.sheetnames), len(wb_out.sheetnames)
    checks["sheet_count"] = {"input": s_in, "output": s_out, "match": s_in == s_out}
    if s_in != s_out:
        score -= 30
        warnings.append(f"Sheet 数量不一致: {s_in} → {s_out}")

    # 每 Sheet 行列
    max_dim_diff = 0
    for name in wb_in.sheetnames:
        ws_in = wb_in[name]
        ws_out = wb_out.get(name)
        if ws_out is None:
            continue
        if ws_in.max_row != ws_out.max_row or ws_in.max_column != ws_out.max_column:
            max_dim_diff += 1
    if max_dim_diff > 0:
        score -= min(30, max_dim_diff * 10)
        warnings.append(f"{max_dim_diff} 个 Sheet 行列范围变化")
    checks["dimension_match"] = max_dim_diff == 0

    checks["warnings_count"] = len(warnings)
    score = max(0, min(100, score))
    return {"score": round(score, 1), "checks": checks, "warnings": warnings}


def validate_document(input_path: str, output_path: str, doc_type: str = None) -> dict:
    """统一入口：根据文件扩展名分发到对应校验器。"""
    import os
    if doc_type is None:
        ext = os.path.splitext(input_path)[1].lower()
        doc_type = ext.lstrip('.')

    if doc_type in ("pptx",):
        return compare_pptx(input_path, output_path)
    elif doc_type in ("docx",):
        return compare_docx(input_path, output_path)
    elif doc_type in ("xlsx", "xlsm"):
        return compare_xlsx(input_path, output_path)
    else:
        return {"score": 100, "checks": {}, "warnings": [], "note": f"Unsupported: {doc_type}"}
