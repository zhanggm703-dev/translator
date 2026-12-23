# Organization: zhanggaoming
"""多模型路由：按语言对/文档类型自动选择最优翻译模型。

规则优先级：document_type > language_pair > default
可通过环境变量 MODEL_ROUTE_RULES 配置（JSON 格式）。
"""
import os
import json
from typing import Optional, Tuple
from loguru import logger


# ── 默认路由规则 ──
_DEFAULT_RULES = {
    # 语言对路由
    "language_pairs": {
        "zh→ja": {"model": "translategemma:27b", "reason": "日语翻译专用"},
        "ja→zh": {"model": "translategemma:27b", "reason": "日语翻译专用"},
        "zh→en": {"model": "translategemma:27b", "reason": "通用中英模型"},
        "en→zh": {"model": "translategemma:27b", "reason": "通用英中模型"},
    },
    # 文档类型路由（优先级高于语言对）
    "document_types": {
        "legal": {"model": "translategemma:27b", "reason": "法律文档需精确翻译"},
        "technical": {"model": "translategemma:27b", "reason": "技术文档"},
        "marketing": {"model": "translategemma:27b", "reason": "营销文案"},
    },
}

_DEFAULT_MODEL = os.getenv("OLLAMA_MODEL", "translategemma:27b")


def _load_rules() -> dict:
    """加载路由规则：环境变量 → 默认"""
    env_rules = os.getenv("MODEL_ROUTE_RULES", "")
    if env_rules:
        try:
            return json.loads(env_rules)
        except json.JSONDecodeError:
            logger.warning("MODEL_ROUTE_RULES 解析失败，使用默认规则")
    return _DEFAULT_RULES


def _detect_doc_type(texts: list) -> str:
    """从文本内容推断文档类型。"""
    sample = " ".join(texts[:min(20, len(texts))]).lower()
    legal_keywords = ["合同", "条款", "保密", "法律", "责任", "agreement", "terms", "liability"]
    tech_keywords = ["api", "config", "服务器", "数据库", "代码", "deploy", "docker"]
    marketing_keywords = ["品牌", "营销", "推广", "客户", "brand", "marketing", "campaign"]

    legal_count = sum(1 for w in legal_keywords if w in sample)
    tech_count = sum(1 for w in tech_keywords if w in sample)
    marketing_count = sum(1 for w in marketing_keywords if w in sample)

    if legal_count >= 2:
        return "legal"
    if tech_count >= 2:
        return "technical"
    if marketing_count >= 2:
        return "marketing"
    return ""


def route_model(source_lang: str, target_lang: str,
                doc_context: str = "", texts: list = None) -> Tuple[str, str]:
    """根据语言对和文档类型选择最佳模型。

    返回 (model_name, reason)。
    """
    rules = _load_rules()

    # 1. 文档类型路由（最高优先级）
    doc_type = ""
    if texts:
        doc_type = _detect_doc_type(texts)
    if not doc_type and doc_context:
        # 从 doc_context 字符串中提取
        ctx_lower = doc_context.lower()
        for dt in ["legal", "technical", "marketing", "financial"]:
            if dt in ctx_lower:
                doc_type = dt
                break

    if doc_type and doc_type in rules.get("document_types", {}):
        rule = rules["document_types"][doc_type]
        return rule["model"], f"文档类型={doc_type}: {rule['reason']}"

    # 2. 语言对路由
    pair_key = f"{source_lang[:2].lower()}→{target_lang[:2].lower()}"
    lang_rules = rules.get("language_pairs", {})
    if pair_key in lang_rules:
        rule = lang_rules[pair_key]
        return rule["model"], f"语言对={pair_key}: {rule['reason']}"

    # 3. 默认模型
    return _DEFAULT_MODEL, "默认模型"


def get_model_for_translation(source_lang: str, target_lang: str,
                               doc_context: str = "", texts: list = None) -> str:
    """获取翻译应使用的模型名（仅返回 model 名）。"""
    model, reason = route_model(source_lang, target_lang, doc_context, texts)
    if model != _DEFAULT_MODEL:
        logger.info(f"[ModelRoute] {model} — {reason}")
    return model
