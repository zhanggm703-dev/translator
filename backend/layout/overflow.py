# Organization: zhanggaoming
"""PPT 文本框溢出检测与自动修复。

在翻译后检测 TextFrame 内容是否超出形状边界，
按优先级自动修复：缩小字号 → 增加形状高度 → 压缩行距。
"""
from pptx.util import Pt, Emu, Inches
from loguru import logger


# ── 估算参数 ──
# CJK 字符宽度 ≈ 1.0 em，ASCII ≈ 0.55 em
# 行高 ≈ 1.2 × 字号
_CJK_WIDTH_RATIO = 1.0
_ASCII_WIDTH_RATIO = 0.55
_LINE_HEIGHT_RATIO = 1.3
_PADDING_EMU = 91440  # ~3.6pt 内边距


def _estimate_text_width_emu(text: str, font_size_pt: float) -> int:
    """估算文本渲染宽度（EMU）。"""
    if font_size_pt <= 0:
        font_size_pt = 12
    total_em = sum(
        _CJK_WIDTH_RATIO if ord(c) > 127 else _ASCII_WIDTH_RATIO
        for c in text
    )
    return int(total_em * Pt(font_size_pt))


def _count_lines(text: str, shape_width_emu: int, font_size_pt: float) -> int:
    """估算文本在给定宽度下会折成几行。"""
    if not text or shape_width_emu <= 0 or font_size_pt <= 0:
        return 0
    text_width = _estimate_text_width_emu(text, font_size_pt)
    # 按 \n 分自然段，每段单独计算折行
    lines = 0
    for paragraph in text.split('\n'):
        if not paragraph.strip():
            lines += 1
            continue
        pw = _estimate_text_width_emu(paragraph, font_size_pt)
        usable = max(shape_width_emu - _PADDING_EMU * 2, 1)
        para_lines = max(1, (pw + usable - 1) // usable)
        lines += para_lines
    return lines


def _estimate_text_height_emu(text: str, shape_width_emu: int, font_size_pt: float) -> int:
    """估算文本渲染高度（EMU）。"""
    lines = _count_lines(text, shape_width_emu, font_size_pt)
    line_height = int(Pt(font_size_pt) * _LINE_HEIGHT_RATIO)
    return lines * line_height + _PADDING_EMU * 2


def detect_overflow(shape, text: str, font_size_pt: float) -> dict:
    """检测文本是否溢出形状。

    返回 {"overflow": bool, "estimated_height": int, "shape_height": int,
           "lines": int, "ratio": float}
    """
    try:
        shape_width = shape.width
        shape_height = shape.height
    except Exception:
        return {"overflow": False}

    if shape_width is None or shape_height is None or font_size_pt <= 0:
        return {"overflow": False}

    est_height = _estimate_text_height_emu(text, shape_width, font_size_pt)

    return {
        "overflow": est_height > shape_height,
        "estimated_height": est_height,
        "shape_height": shape_height,
        "lines": _count_lines(text, shape_width, font_size_pt),
        "ratio": est_height / shape_height if shape_height > 0 else 0,
    }


def auto_fix_overflow(shape, text: str, current_font_size_pt: float,
                      min_font_pt: float = 6.0, max_height_increase: float = 1.5) -> dict:
    """自动修复文本框溢出。

    策略（按优先级）：
    1. 缩小字号（不低于 min_font_pt）
    2. 增加形状高度（不超过 max_height_increase 倍）
    3. 两者结合

    返回 {"fixed": bool, "new_font_size": float, "new_height": int, "method": str}
    """
    info = detect_overflow(shape, text, current_font_size_pt)
    if not info["overflow"]:
        return {"fixed": True, "new_font_size": current_font_size_pt,
                "new_height": info["shape_height"], "method": "none_needed"}

    shape_width = shape.width
    shape_height = shape.height
    overflow_ratio = info["ratio"]

    # 策略 1：缩小字号
    if current_font_size_pt > min_font_pt:
        # 根据溢出比例估算所需字号
        target_size = max(min_font_pt, current_font_size_pt / (overflow_ratio ** 0.7))
        target_size = round(target_size * 2) / 2  # 0.5pt 步进

        # 验证缩小后是否仍然溢出
        recheck = _estimate_text_height_emu(text, shape_width, target_size)
        if recheck <= shape_height:
            logger.info(
                f"[Overflow] 缩小字号修复: {current_font_size_pt:.1f}pt → {target_size:.1f}pt "
                f"(溢出率 {overflow_ratio:.1f}x)"
            )
            return {"fixed": True, "new_font_size": target_size,
                    "new_height": shape_height, "method": "shrink_font"}

    # 策略 2：增加形状高度
    if overflow_ratio <= max_height_increase:
        new_height = int(shape_height * overflow_ratio * 1.05)  # +5% 余量
        logger.info(
            f"[Overflow] 增加高度修复: {shape_height} → {new_height} EMU "
            f"(溢出率 {overflow_ratio:.1f}x)"
        )
        return {"fixed": True, "new_font_size": current_font_size_pt,
                "new_height": new_height, "method": "grow_height"}

    # 策略 3：组合（缩小 + 增加高度）
    if current_font_size_pt > min_font_pt:
        target_size = max(min_font_pt, current_font_size_pt / 1.5)
        new_height = int(shape_height * min(overflow_ratio / 1.5, max_height_increase))
        recheck = _estimate_text_height_emu(text, shape_width, target_size)
        if recheck <= new_height:
            logger.info(
                f"[Overflow] 组合修复: 字号 {current_font_size_pt:.1f}→{target_size:.1f}pt, "
                f"高度 {shape_height}→{new_height}"
            )
            return {"fixed": True, "new_font_size": target_size,
                    "new_height": new_height, "method": "combined"}

    # 无法修复 — 设到最小字号 + 最大高度
    logger.warning(
        f"[Overflow] 无法完全修复: 溢出率 {overflow_ratio:.1f}x, "
        f"已降至最小字号 {min_font_pt}pt + {max_height_increase}x 高度"
    )
    return {"fixed": False, "new_font_size": min_font_pt,
            "new_height": int(shape_height * max_height_increase), "method": "fallback"}


def apply_fix(shape, fix: dict) -> bool:
    """将修复结果应用到形状。"""
    if fix.get("method") == "none_needed":
        return False

    changed = False
    if fix["new_font_size"] > 0:
        for para in shape.text_frame.paragraphs:
            for run in para.runs:
                if run.font.size is not None:
                    run.font.size = Pt(fix["new_font_size"])
                    changed = True

    if fix["new_height"] > 0:
        try:
            shape.height = fix["new_height"]
            changed = True
        except Exception:
            pass

    return changed
