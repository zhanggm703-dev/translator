# Organization: zhanggaoming
"""OCR 图片翻译：提取文字 → 翻译 → 坐标回填（不重新生成图片，只覆盖文字区域）"""
import io
from typing import List, Tuple, Optional
from PIL import Image, ImageDraw, ImageFont
from loguru import logger

try:
    import pytesseract
    HAS_TESSERACT = True
except ImportError:
    HAS_TESSERACT = False


# ── OCR 语言映射 ──
_LANG_MAP = {
    "chinese": "chi_sim", "中文": "chi_sim", "简体中文": "chi_sim",
    "japanese": "jpn", "日文": "jpn", "日语": "jpn", "日本語": "jpn",
    "english": "eng", "English": "eng",
    "korean": "kor", "Korean": "kor",
}


def _ocr_lang(target_lang: str) -> str:
    """将界面语言映射到 tesseract 语言代码"""
    return _LANG_MAP.get(target_lang, _LANG_MAP.get(target_lang.lower(), "eng"))


# ═══════════════════════════════════════════
# 文字提取
# ═══════════════════════════════════════════

def extract_text_boxes(image_data: bytes, lang: str = "chi_sim+eng") -> List[dict]:
    """从图片中提取文字及其边界框。

    返回 [{"text": str, "x": int, "y": int, "w": int, "h": int, "conf": float}, ...]
    """
    if not HAS_TESSERACT:
        logger.warning("pytesseract 未安装，OCR 不可用")
        return []

    try:
        img = Image.open(io.BytesIO(image_data))
        # 获取 word-level 数据
        data = pytesseract.image_to_data(img, lang=lang, output_type=pytesseract.Output.DICT)
        boxes = []
        for i in range(len(data["text"])):
            text = data["text"][i].strip()
            conf = int(data["conf"][i]) if data["conf"][i] != "-1" else 0
            if text and conf > 30 and len(text) > 1:
                boxes.append({
                    "text": text,
                    "x": data["left"][i],
                    "y": data["top"][i],
                    "w": data["width"][i],
                    "h": data["height"][i],
                    "conf": conf,
                })
        return boxes
    except Exception as e:
        logger.warning(f"OCR 文字提取失败: {e}")
        return []


def extract_full_text(image_data: bytes, lang: str = "chi_sim+eng") -> str:
    """提取图片中所有文字（无坐标）。"""
    if not HAS_TESSERACT:
        return ""
    try:
        img = Image.open(io.BytesIO(image_data))
        return pytesseract.image_to_string(img, lang=lang).strip()
    except Exception as e:
        logger.warning(f"OCR 全文提取失败: {e}")
        return ""


# ═══════════════════════════════════════════
# 文字回填（在原图上覆盖翻译文字）
# ═══════════════════════════════════════════

def _estimate_font_size(text: str, max_width: int, max_height: int) -> int:
    """估算能放入 (max_width, max_height) 区域的最大字号。"""
    # CJK 约 1em/char，ASCII 约 0.6em/char
    visual_width = sum(1.0 if ord(c) > 127 else 0.6 for c in text)
    lines = max(1, int(visual_width * 1.05 / max(max_width, 1)) + 1)
    line_height = max_height // max(lines, 1)
    char_width = max_width // max(int(visual_width / max(lines, 1)), 1)
    return max(8, min(line_height, char_width, 72))


def redraw_text_on_image(
    image_data: bytes,
    boxes: List[dict],
    translations: dict,
    output_format: str = "PNG",
) -> bytes:
    """在图片上覆盖翻译文字。

    boxes: OCR 提取的边界框列表（含 "text" key 用作 translations 的 key）
    translations: {original_text: translated_text}
    返回修改后的图片字节。
    """
    if not boxes:
        return image_data

    try:
        img = Image.open(io.BytesIO(image_data)).convert("RGB")
        draw = ImageDraw.Draw(img)

        for box in boxes:
            text = box["text"]
            translated = translations.get(text, "")
            if not translated or translated == text:
                continue

            x, y, w, h = box["x"], box["y"], box["w"], box["h"]
            # 擦除原文区域（用背景色填充，近似白色）
            draw.rectangle([x - 1, y - 1, x + w + 1, y + h + 1], fill=(255, 255, 255))

            # 估算字体大小
            font_size = _estimate_font_size(translated, w, h)
            try:
                font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", font_size)
            except Exception:
                font = ImageFont.load_default()

            # 文字居中绘制
            bbox = draw.textbbox((0, 0), translated, font=font)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
            tx = x + (w - tw) // 2
            ty = y + (h - th) // 2
            draw.text((tx, ty), translated, fill=(0, 0, 0), font=font)

        buf = io.BytesIO()
        img.save(buf, format=output_format)
        return buf.getvalue()
    except Exception as e:
        logger.warning(f"OCR 文字回填失败: {e}")
        return image_data


# ═══════════════════════════════════════════
# 完整流程
# ═══════════════════════════════════════════

def translate_image(
    image_data: bytes,
    target_lang: str,
    translate_fn,  # callable(text, target_lang) → translated_text
    source_lang: str = "chi_sim+eng",
) -> Tuple[bytes, int]:
    """翻译图片中的文字：OCR 提取 → 翻译 → 回填。

    返回 (modified_image_bytes, text_item_count)。
    """
    if not HAS_TESSERACT:
        return image_data, 0

    ocr_lang = f"{_ocr_lang(target_lang)}+eng"

    # 1. 提取文字
    boxes = extract_text_boxes(image_data, lang=ocr_lang)
    if not boxes:
        # 回退：提取全文
        full = extract_full_text(image_data, lang=ocr_lang)
        if not full or len(full) < 3:
            return image_data, 0
        # 全文翻译但不回填（无法定位）
        return image_data, 0

    # 2. 翻译每个文字块
    unique_texts = list(set(b["text"] for b in boxes if b["text"]))
    translations = {}
    for text in unique_texts:
        try:
            translations[text] = translate_fn(text, target_lang)
        except Exception:
            translations[text] = text

    # 3. 回填
    result = redraw_text_on_image(image_data, boxes, translations)
    return result, len(boxes)
