# Organization: zhanggaoming
"""
翻译服务主模块
- 引擎管理（初始化、热切换）
- 文本分块、跳过检测
- 单条翻译、批量翻译
- TXT 文件翻译
"""
import re
import json
import os
import time
import uuid
from typing import Optional
from sqlalchemy.orm import Session
from loguru import logger
from database import SessionLocal
from config import TRANSLATE_ENGINE

# ── 从拆分的子模块导入 ──
from services.engines.base import TranslateEngineBase
from services.engines.factory import TranslatorFactory
from services.memory import apply_terms, query_memory, save_memory


# ═══════════════════════════════════════════
# 混合 CJK 文本拆分 — 只送需翻译的部分给模型
# ═══════════════════════════════════════════

def _is_target_lang_text(text: str, target_lang: str) -> bool:
    """判断文本是否已是目标语言（不需要翻译）"""
    tl = target_lang.lower() if target_lang else ""
    t = text.strip()
    if not t or len(t) <= 1:
        return False

    if tl in ("japanese", "日文", "日语", "日本語"):
        # 有假名 → 日文
        return bool(re.search(r"[\u3040-\u309f\u30a0-\u30ff]", t))
    elif tl in ("chinese", "中文", "汉语"):
        # 无假名无韩文有汉字 → 中文
        has_kana = bool(re.search(r"[\u3040-\u309f\u30a0-\u30ff]", t))
        has_hangul = bool(re.search(r"[\uac00-\ud7af]", t))
        return bool(re.search(r"[\u4e00-\u9fff]", t)) and not has_kana and not has_hangul
    return False


def _split_mixed_cjk(text: str, target_lang: str) -> list:
    """将混合 CJK 文本按分隔符拆分为独立片段。

    策略：按 \n 和 / 拆分，每个片段独立翻译后拼回。
    不尝试检测片段语言——由模型的 system prompt 决定是否翻译。
    这保证内容不会丢失（最多是日文段被误翻，不会整段消失）。
    """
    tl = target_lang.lower() if target_lang else ""
    if tl not in ("japanese", "日文", "日语", "日本語",
                  "chinese", "中文", "汉语"):
        return [(text, True)]

    lines = text.split("\n")
    segments = []
    has_split = False
    for i, line in enumerate(lines):
        if i > 0:
            segments.append(("\n", False))
            has_split = True

        parts = re.split(r"(/)", line)
        if len(parts) > 1:
            has_split = True
        for part in parts:
            if part == "/":
                segments.append(("/", False))
            elif part.strip():
                segments.append((part, True))

    # 没有实际拆分（单段）→ 不分
    if not has_split:
        return [(text, True)]

    return segments


def _reconstruct_mixed(segments: list, translations: dict) -> str:
    """用翻译结果重建混合文本"""
    result = []
    for seg_text, should_translate in segments:
        if should_translate and seg_text in translations:
            result.append(translations[seg_text])
        else:
            result.append(seg_text)
    return "".join(result)


# ═══════════════════════════════════════════
# 全局引擎实例 + 热切换（带缓存，避免每请求 stat 文件）
# ═══════════════════════════════════════════

translator_engine: TranslateEngineBase = None  # type: ignore
_engine_config_mtime: float = 0
_engine_check_last: float = 0
_ENGINE_CHECK_INTERVAL = 10  # 每 10 秒最多检查一次配置文件


def _init_engine():
    global translator_engine, _engine_config_mtime, _engine_check_last

    # 启动时从配置文件同步到 os.environ（覆盖 docker-compose 的默认值）
    try:
        from config import ENGINE_CONFIG_FILE
        if os.path.exists(ENGINE_CONFIG_FILE):
            with open(ENGINE_CONFIG_FILE) as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("TRANSLATE_ENGINE="):
                        os.environ["TRANSLATE_ENGINE"] = line.split("=", 1)[1]
                    elif line.startswith("MODEL="):
                        os.environ["MODEL"] = line.split("=", 1)[1]
                        os.environ["OLLAMA_MODEL"] = line.split("=", 1)[1]
                    elif line.startswith("VLLM_MODEL="):
                        os.environ["VLLM_MODEL"] = line.split("=", 1)[1]
            _engine_config_mtime = os.path.getmtime(ENGINE_CONFIG_FILE)
    except Exception:
        _engine_config_mtime = 0

    translator_engine = TranslatorFactory.create_engine()
    _engine_check_last = time.time()
    engine_name = os.getenv("TRANSLATE_ENGINE", "ollama")
    model = os.getenv("MODEL", "") if engine_name == "ollama" else os.getenv("VLLM_MODEL", "")
    logger.info(f"翻译引擎就绪: {engine_name} / {model} ({translator_engine.engine_name})")


def _check_engine_reload():
    """检测引擎配置是否被热切换（最多 10 秒检查一次，避免每请求 stat）
    
    同时从 .engine_config 文件同步 MODEL / VLLM_MODEL 到 os.environ，
    确保 Celery worker 进程也能拿到 API 进程写入的模型名变更。
    """
    global translator_engine, _engine_config_mtime, _engine_check_last
    if translator_engine is None:
        _init_engine()
        return
    now = time.time()
    if now - _engine_check_last < _ENGINE_CHECK_INTERVAL:
        return
    _engine_check_last = now
    try:
        from config import ENGINE_CONFIG_FILE
        if os.path.exists(ENGINE_CONFIG_FILE):
            mtime = os.path.getmtime(ENGINE_CONFIG_FILE)
            if mtime > _engine_config_mtime:
                logger.info("检测到引擎配置变更，同步 env 并重新加载...")
                # 从配置文件同步模型名到 os.environ（Worker 进程需要）
                with open(ENGINE_CONFIG_FILE) as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("TRANSLATE_ENGINE="):
                            os.environ["TRANSLATE_ENGINE"] = line.split("=", 1)[1]
                        elif line.startswith("MODEL="):
                            os.environ["MODEL"] = line.split("=", 1)[1]
                            os.environ["OLLAMA_MODEL"] = line.split("=", 1)[1]
                        elif line.startswith("VLLM_MODEL="):
                            os.environ["VLLM_MODEL"] = line.split("=", 1)[1]
                _init_engine()
    except Exception:
        pass


def reload_translator_engine():
    """热重载翻译引擎 — admin 面板切换引擎后调用"""
    global translator_engine
    translator_engine = TranslatorFactory.create_engine()
    engine_name = os.getenv("TRANSLATE_ENGINE", "ollama")
    model = os.getenv("MODEL", "") if engine_name == "ollama" else os.getenv("VLLM_MODEL", "")
    logger.info(f"翻译引擎已热切换: {engine_name} / {model} ({translator_engine.engine_name})")


try:
    _init_engine()
except Exception as e:
    logger.warning(f"翻译引擎初始化失败（将在首次请求时重试）: {e}")


# ═══════════════════════════════════════════
# 文本分块
# ═══════════════════════════════════════════

def split_chunks(text: str, max_length: int = 2000, overlap: int = 200) -> list:
    """按段落分块，每块不超过 max_length 字符，相邻块共享 overlap 字符上下文"""
    paragraphs = text.split("\n\n")
    chunks = []
    current = ""
    prev_tail = ""

    for p in paragraphs:
        if len(current) + len(p) + 2 > max_length:
            if current:
                chunks.append(current)
                # 保存末尾 overlap 字符用于下一块
                prev_tail = current[-overlap:] if len(current) > overlap else current
            if len(p) > max_length:
                sentences = re.split(r"(?<=[。！？.!?])\s*", p)
                current = prev_tail + " " if prev_tail else ""
                for s in sentences:
                    if len(current) + len(s) + 1 > max_length:
                        if current.strip():
                            chunks.append(current.strip())
                            prev_tail = current[-overlap:] if len(current) > overlap else current
                        current = prev_tail + " " + s if prev_tail else s
                    else:
                        current = current + " " + s if current.strip() else s
            else:
                current = (prev_tail + "\n\n" + p) if prev_tail else p
        else:
            current = current + "\n\n" + p if current else p

    if current.strip():
        chunks.append(current.strip())

    return chunks


# ═══════════════════════════════════════════
# 跳过检测
# ═══════════════════════════════════════════

_SKIP_PATTERNS = [
    re.compile(r"^[\d\s.,;\-+*/%=()（）\[\]{}]+$"),
    re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$"),
    re.compile(r"^https?://\S+$"),
    re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}$"),
    re.compile(r"^\d{1,2}[-/]\d{1,2}[-/]\d{4}$"),
    re.compile(r"^\d{1,2}/\d{1,2}/\d{4}$"),
    re.compile(r"^[A-Za-z0-9_\-\.]+$"),
    re.compile(r"^[\d\s,.]*[¥$€£][\d\s,.]*$"),
    re.compile(r"^[A-Z]{2,10}$"),
]


def should_translate(text: str, target_lang: str = None) -> bool:
    """快速判断文本是否需要翻译。返回 False 则跳过。

    当 target_lang 已明确时，检测文本是否已完全为目标语言，避免无效翻译。
    """
    if not text or not text.strip():
        return False
    t = text.strip()
    if len(t) <= 2:
        return False
    for pat in _SKIP_PATTERNS:
        if pat.match(t):
            if pat is _SKIP_PATTERNS[6] and re.fullmatch(r'[A-Za-z]+', t):
                continue
            return False

    has_cjk = bool(re.search(r"[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]", t))
    if not has_cjk and " " in t and len(t) > 3:
        return True
    if not has_cjk:
        return True

    # ── 目标语言检测：文本已纯为目标语言时跳过 ──
    if target_lang:
        tl = target_lang.lower()

        # 日文目标：有假名时仍需检查是否混有中文 → 含3个以上汉字且无假名的片段需要翻译
        if tl in ("japanese", "日文", "日语", "日本語"):
            has_kana = bool(re.search(r"[\u3040-\u309f\u30a0-\u30ff]", t))
            has_han = bool(re.search(r"[\u4e00-\u9fff]", t))
            # 完全没有汉字 → 已是纯日文（纯假名或英文），跳过
            if not has_han:
                return False
            # 有汉字但每个汉字都紧邻假名（如送り仮名） → 纯日文，跳过
            if has_kana:
                stripped = re.sub(r"[\u3040-\u309f\u30a0-\u30ff\u3000-\u303f\uff00-\uffef]", " ", t)
                cn_chars = re.findall(r"[\u4e00-\u9fff]", stripped)
                if len(cn_chars) < 5:
                    return False

        # 中文目标：有汉字、无假名、无韩文 → 纯中文，跳过
        elif tl in ("chinese", "中文", "汉语", "简体中文", "繁體中文"):
            has_han = bool(re.search(r"[\u4e00-\u9fff]", t))
            has_kana = bool(re.search(r"[\u3040-\u309f\u30a0-\u30ff]", t))
            has_hangul = bool(re.search(r"[\uac00-\ud7af]", t))
            if has_han and not has_kana and not has_hangul:
                # 检查是否夹带拉丁单词（中英混合不应跳过）
                latin_words = re.findall(r"[A-Za-z]{3,}", t)
                if not latin_words:
                    return False

        # 韩文目标：有谚文、无汉字、无假名 → 纯韩文，跳过
        elif tl in ("korean", "韩语", "한국어", "조선어"):
            has_hangul = bool(re.search(r"[\uac00-\ud7af]", t))
            has_han = bool(re.search(r"[\u4e00-\u9fff]", t))
            has_kana = bool(re.search(r"[\u3040-\u309f\u30a0-\u30ff]", t))
            if has_hangul and not has_han and not has_kana:
                return False

        # 英语目标：全 ASCII 无 CJK 字符 → 跳过
        elif tl in ("english", "英语", "英文"):
            if re.fullmatch(r"[\x00-\x7f\s]+", t):
                return False

        # 法语/德语/西语等拉丁语系目标：全拉丁字符无 CJK → 跳过
        elif tl in ("french", "法语", "法文", "german", "德语", "德文",
                     "spanish", "西班牙语", "italian", "意大利语",
                     "portuguese", "葡萄牙语", "russian", "俄语", "русский"):
            if not re.search(r"[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff\uac00-\ud7af]", t):
                return False

    return True


# ═══════════════════════════════════════════
# 翻译输出验证 — 防止幻觉/截断结果污染缓存
# ═══════════════════════════════════════════

def _validate_output(source: str, result: str, target_lang: str) -> bool:
    """验证翻译输出是否合理，防止幻觉/截断结果被缓存。

    返回 True 表示输出可信，False 表示应丢弃结果，不走缓存直接重新翻译。
    """
    if not result or not result.strip():
        return False

    src_len = len(source)
    out_len = len(result)

    # 1. 长度比例：输出不应短于输入的 25%（排除极短输入）
    if src_len > 10 and out_len < src_len * 0.25:
        logger.warning(f"[输出验证] 翻译结果异常短: src={src_len} out={out_len} 比例={out_len/src_len:.2f}")
        return False

    # 2. 输出不应比输入长过多（可能是模型开始胡说）
    #    短输入（≤20字符）：CJK 语言用 5x 阈值（中日韩翻译自然膨胀 2-4x），
    #    非 CJK 用 3x。长输入统一 5x。
    cjk_langs = ("japanese", "日文", "日语", "日本語", "chinese", "中文", "汉语", "korean", "韩语")
    is_cjk_target = target_lang.lower() in cjk_langs if target_lang else False
    short_threshold = 5 if is_cjk_target else 3
    short_min_out = 50 if is_cjk_target else 30

    if src_len <= 20:
        if out_len > src_len * short_threshold and out_len > short_min_out:
            logger.warning(f"[输出验证] 短输入翻译结果异常长: src={src_len} out={out_len} src_text={source[:40]}")
            return False
    elif out_len > src_len * 5:
        logger.warning(f"[输出验证] 翻译结果异常长: src={src_len} out={out_len}")
        return False
    # 2.5 检测译文是否残留批量编号【N】标记
    if re.search(r"【\d+】", result):
        logger.warning(f"[输出验证] 译文残留批量编号【N】: {result[:80]}")
        return False

    # 3. 目标语言字符集验证
    tl = target_lang.lower() if target_lang else ""

    # 日文目标：纯汉字日语词（如"確認""翻訳"）是正常的，不拒绝
    # 只在无假名 + 含有简体中文特有字时才标记为可疑
    if tl in ("japanese", "日文", "日语", "日本語"):
        has_kana = bool(re.search(r"[\u3040-\u309f\u30a0-\u30ff]", result))
        is_all_ascii = bool(re.fullmatch(r"[\x00-\x7f\s]+", result))
        if not has_kana and not is_all_ascii:
            # 检查是否含中文特有字（不在日文常用汉字范围内）
            cn_only = re.findall(r'[么这们啥咋咱她您]', result)
            has_han = bool(re.search(r"[\u4e00-\u9fff]", result))
            if has_han and out_len > 5 and len(cn_only) > 0:
                logger.warning(f"[输出验证] 日文结果含中文特有字（可能为中文）: {result[:50]}")
                return False

    # 中文目标：输出不应全是假名
    if tl in ("chinese", "中文", "汉语"):
        kana_only = re.sub(r"[\u3040-\u309f\u30a0-\u30ff\s\d\W]", "", result)
        if not kana_only.strip() and bool(re.search(r"[\u3040-\u309f\u30a0-\u30ff]{5,}", result)):
            logger.warning(f"[输出验证] 中文翻译结果全为假名: {result[:50]}")
            return False

    return True


# ═══════════════════════════════════════════
# 批量翻译
# ═══════════════════════════════════════════

BATCH_SIZE = 16


def _build_doc_context(texts: list) -> str:
    """从文本特征快速推断文档领域和风格，返回上下文提示。

    不调用模型，纯规则推断（< 1ms），足够区分常见文档类型。
    """
    if not texts or len(texts) < 2:
        return ""

    sample = " ".join(texts[: min(15, len(texts))])
    lower = sample.lower()

    indicators = []

    # 金融/财务
    if any(w in lower for w in ("revenue", "profit", "margin", "yoy", "q1", "q2", "q3", "q4",
                                  "营收", "利润", "毛利率", "同比", "季度", "财报", "予算", "決算")):
        indicators.append("financial report / 财务报告")
    # 技术/工程
    if any(w in lower for w in ("api", "sdk", "docker", "config", "deploy", "server",
                                  "接口", "部署", "配置", "服务器", "代码", "数据库")):
        indicators.append("technical document / 技术文档")
    # 法律/合规
    if any(w in lower for w in ("agreement", "terms", "confidential", "liability",
                                  "合同", "保密", "条款", "责任", "法律", "同意書")):
        indicators.append("legal document / 法律文件")
    # 营销/商务
    if any(w in lower for w in ("announcement", "launch", "promotion", "marketing",
                                  "发布", "推广", "营销", "通知", "お知らせ", "案内")):
        indicators.append("business announcement / 商务通知")
    # 人事/管理
    if any(w in lower for w in ("employee", "training", "review", "evaluation",
                                  "员工", "培训", "考核", "评估", "人事", "研修")):
        indicators.append("HR/management / 人事管理")

    tone = ""
    if any(w in lower for w in ("please", "thank", "dear", "请", "谢谢", "尊敬的",
                                  "お願い", "拝啓", "敬具")):
        tone = "formal/polite tone"
    elif any(w in lower for w in ("warning", "caution", "注意", "警告", "禁止")):
        tone = "authoritative/warning tone"

    parts = []
    if indicators:
        parts.append(f"Document type: {', '.join(indicators)}")
    if tone:
        parts.append(f"Tone: {tone}")

    if parts:
        return "DOCUMENT CONTEXT (use consistent terminology and style):\n" + "\n".join(parts) + "\n"
    return ""


def _japanese_rules(target_lang: str) -> str:
    """日语翻译专用规则：敬語、ビジネス用語、禁止逐字直译"""
    tl = target_lang.lower() if target_lang else ""
    if tl not in ("japanese", "日文", "日语", "日本語"):
        return ""
    return (
        "- JAPANESE TRANSLATION RULES:\n"
        "- Use natural, fluent Japanese — NOT word-for-word translation from Chinese.\n"
        "- Use です/ます体 for business documents. Use appropriate 敬語 (keigo) for formal contexts.\n"
        "- Convert Chinese-specific terms to natural Japanese equivalents:\n"
        "  「考核」→「評価」、「指标」→「指標」、「通知」→「お知らせ」、\n"
        "  「注意事项」→「注意事項」、「工作总结」→「業務報告」\n"
        "- Chinese names (people, places) keep their original kanji, add furigana if ambiguous.\n"
        "- Numbers and dates use Japanese format, not Chinese (e.g. 「1,000万元」→「1,000万円」).\n"
        "- DO NOT output Chinese characters that don't exist in Japanese (e.g. 「啥」「咋」「咱」→ convert to proper Japanese).\n"
        "- If the source text is ambiguous between Japanese and Chinese, prefer the Japanese reading.\n"
    )


def batch_translate(
    texts: list,
    target_lang: str = "Chinese",
    source_lang: str = "auto",
    progress_callback=None,
    pause_check=None,
    db: Optional[Session] = None,
    cancel_event=None,
    user_id: int = None,
    task_id: str = None,
    doc_context: str = "",
    contexts: dict = None,
) -> dict:
    """批量翻译。将 texts 列表分批发送给翻译引擎，返回 {原文: 译文} 字典。

    支持 task_id 断点续跑。doc_context 为可选的文档类型/风格上下文，
    注入到 prompt 中提高术语和风格一致性。
    contexts 为可选 dict {text: (before, after)}，提供上下文提高翻译准确性。
    """
    if not texts:
        return {}

    _close_db = db is None
    if _close_db:
        db = SessionLocal()

    _check_engine_reload()

    # ── 多模型路由 ──
    try:
        from services.model_router import get_model_for_translation
        routed_model = get_model_for_translation(source_lang, target_lang, doc_context, texts if texts else [])
    except Exception:
        routed_model = None

    try:
        # ── 断点续跑：加载已翻译的结果 ──
        results = {}
        done = 0
        done_chars = 0
        total = len(texts)
        total_chars = sum(len(t) for t in texts) or 1

        if task_id:
            from services.checkpoint import load_checkpoint
            cp = load_checkpoint(task_id)
            if cp:
                results = cp.get("done_results", {})
                done = len(results)
                done_chars = sum(len(t) for t in results)

        # 记忆库 + Redis 缓存查询（跳过已在断点中的文本）
        from services.cache import cache_get, cache_get_normalized, cache_fuzzy_get, cache_batch_get

        # 批量缓存查询：一次 Redis pipeline
        unchecked = [t for t in texts if t not in results]
        if unchecked:
            batch_hits = cache_batch_get(source_lang, target_lang, unchecked)
            for text, cached in batch_hits.items():
                results[text] = cached
                done += 1
                done_chars += len(text)

        for text in texts:
            if text in results:
                continue
            # Redis 缓存（最快）
            cached = cache_get(source_lang, target_lang, text)
            if cached:
                results[text] = cached
                done += 1
                done_chars += len(text)
                continue
            # 规范化缓存回退
            cached = cache_get_normalized(source_lang, target_lang, text)
            if cached:
                results[text] = cached
                done += 1
                done_chars += len(text)
                continue
            # 模糊匹配回退（5-30字短文本）
            cached = cache_fuzzy_get(source_lang, target_lang, text)
            if cached:
                results[text] = cached
                done += 1
                done_chars += len(text)
                continue
            # SQLite 记忆库
            text_with_terms = apply_terms(text, target_lang, db, user_id=user_id)
            cached = query_memory(text_with_terms, source_lang, target_lang, db, user_id=user_id)
            if cached:
                results[text] = cached
                done += 1
                done_chars += len(text)

        # 对未命中的文本先做术语替换再发送给引擎
        remaining_tuples = [(t, i) for i, t in enumerate(texts) if t not in results]

        # 报告记忆库命中后的初始进度
        if progress_callback and done > 0:
            progress_callback(done_chars, total_chars, f"记忆库命中 {done}/{total}项")

        remaining_texts = [(apply_terms(t, target_lang, db, user_id=user_id), i, t)
                          for t, i in remaining_tuples]
        if not remaining_texts:
            # 全部命中（记忆库 + 断点），清理断点后返回
            if task_id:
                from services.checkpoint import delete_checkpoint
                delete_checkpoint(task_id)
            return results

        # ── 混合 CJK 文本拆分：中日文混排的单元格拆成独立片段 ──
        # 例: "考核内容/評価内容" → 拆为 "考核内容" + "評価内容" 各自翻译
        mixed_map = {}  # original_text → (segments列表, 需翻译文本列表)
        flat_texts = []  # 扁平化后的所有待翻译文本（含拆分片段）
        for term_text, orig_idx, orig_text in remaining_texts:
            segments = _split_mixed_cjk(term_text, target_lang)
            # 断点续跑：跳过已在 results 中的分段
            need_translate = [s for s, need in segments if need and s not in results]
            # 有分隔符（"/"、"\n"）即视为混合文本，即使所有文本段都需翻译
            has_separator = any(s in ("/", "\n") for s, _ in segments)
            if has_separator and len(need_translate) > 1:
                mixed_map[orig_text] = (segments, need_translate)
                flat_texts.extend(need_translate)
            else:
                flat_texts.append(term_text)

        # 用拆分后的扁平列表替换 original texts 做批翻译
        # 重建 remaining_texts 用于 batch loop
        remaining_texts = [(t, i, t) for i, t in enumerate(flat_texts)]

        # while 循环替代 for，支持暂停恢复后重跑当前批次
        batch_idx = 0
        while batch_idx < len(remaining_texts):
            batch = remaining_texts[batch_idx:batch_idx + BATCH_SIZE]
            batch_items = [t for t, _, _ in batch]          # term-replaced
            batch_original = [t for _, _, t in batch]        # original

            # Placeholder 保护：每个 item 替换 URL/Email/代码等为占位符
            from translation import protect_text, recover_text
            batch_maps = {}  # index → placeholder_map (同时用 batch_items 和 batch_original 索引)
            protected_items = []
            for j, t in enumerate(batch_items):
                pt, pmap = protect_text(t)
                protected_items.append(pt)
                if pmap:
                    batch_maps[j] = pmap

            if pause_check:
                pause_check()
            if cancel_event and cancel_event.is_set():
                raise Exception("任务已取消")

            # 使用 JSON 数组格式，零解析歧义
            items_json = json.dumps(protected_items, ensure_ascii=False)

            _mixed_rule = (
                f"- IMPORTANT: Some items may contain a mix of {target_lang} and other languages. "
                f"Translate the non-{target_lang} parts to {target_lang}. "
                f"Copy already-{target_lang} parts verbatim.\n"
            )

            prompt = (
                f"{doc_context}"
                f"Translate the following {len(batch_items)} items to {target_lang}.\n"
                f"CRITICAL: Output ONLY a valid JSON array with exactly {len(batch_items)} translations.\n"
                f"Format: [\"translation1\", \"translation2\", ...]\n"
                f"- Do NOT add any text before or after the JSON array.\n"
                f"- Preserve ALL formatting: numbers, dates, special characters.\n"
                f"- If an item is already entirely in {target_lang}, copy it unchanged.\n"
                f"{_mixed_rule}"
                f"- For ambiguous terms, choose the most natural translation in context.\n"
                f"{_japanese_rules(target_lang)}\n"
                f"Items to translate:\n{items_json}"
            )

            batch_ok = False
            try:
                translated_text = translator_engine.translate(prompt, target_lang, source_lang, cancel_event=cancel_event, model=routed_model)
                batch_ok = True

                # ── JSON 数组解析（零歧义）──
                batch_done = {}
                fallback_queue = []

                # 尝试从模型输出中提取 JSON 数组
                json_match = re.search(r'\[[\s\S]*\]', translated_text)
                if json_match:
                    try:
                        parsed = json.loads(json_match.group())
                        if isinstance(parsed, list):
                            for j in range(len(batch_items)):
                                if j < len(parsed) and isinstance(parsed[j], str) and parsed[j].strip():
                                    line = parsed[j].strip()
                                    if _validate_output(batch_original[j], line, target_lang):
                                        pmap = batch_maps.get(j)
                                        if pmap:
                                            line = recover_text(line, pmap)
                                        batch_done[batch_original[j]] = line
                                        try:
                                            save_memory(batch_original[j], source_lang, target_lang, line, db, user_id=user_id)
                                        except Exception:
                                            pass
                                    else:
                                        fallback_queue.append(batch_original[j])
                                else:
                                    fallback_queue.append(batch_original[j])
                        else:
                            fallback_queue = batch_original[:]
                    except json.JSONDecodeError:
                        fallback_queue = batch_original[:]
                else:
                    logger.info(f"[batch_translate] 模型未输出 JSON 数组，全量 fallback (offset={batch_idx})")
                    fallback_queue = batch_original[:]

                # 先写入本批成功解析的结果
                for text, translation in batch_done.items():
                    results[text] = translation
                    done += 1
                    done_chars += len(text)

                # ── 报进度 ──
                if progress_callback:
                    progress_callback(done_chars, total_chars, f"翻译中... {done}/{total}项")
                if task_id:
                    from services.checkpoint import save_checkpoint
                    save_checkpoint(task_id, dict(results), total)

                # ── 逐条翻译 fallback 条目 ──
                for text in fallback_queue:
                    if pause_check:
                        pause_check()
                    if cancel_event and cancel_event.is_set():
                        raise Exception("任务已取消")
                    try:
                        results[text] = translate(text, target_lang, source_lang, save_to_memory=False, db=db, cancel_event=cancel_event)
                    except Exception:
                        # 翻译失败不能把原文伪装成译文，否则任务会被错误标记为成功。
                        logger.exception("逐条 fallback 翻译失败: %s", text[:80])
                        raise
                    done += 1
                    done_chars += len(text)
                    if progress_callback:
                        progress_callback(done_chars, total_chars, f"翻译中... {done}/{total}项")
                    if task_id:
                        from services.checkpoint import save_checkpoint
                        save_checkpoint(task_id, dict(results), total)

            except Exception as e:
                if cancel_event and cancel_event.is_set():
                    logger.info(f"[batch_translate] 批次被中断，等待恢复 (offset={batch_idx})")
                    if pause_check:
                        pause_check()
                    continue
                logger.exception(f"批量翻译失败 (batch offset={batch_idx}, size={len(batch_items)}): {e}")
                # 不再静默跳过失败批次；交给 worker 的重试/失败状态处理，
                # 避免返回缺少翻译内容的"成功"结果。
                raise

            # 成功或跳过错误后，推进到下一批
            if batch_ok:
                batch_idx += BATCH_SIZE

        # ── 重建混合 CJK 文本 ──
        # 断点兼容：seg_translations 需包含所有待译分段（不仅是本轮翻译的）
        for orig_text, (segments, need_translate) in mixed_map.items():
            seg_translations = {}
            all_to_translate = [s for s, need in segments if need]
            for seg in all_to_translate:
                seg_translations[seg] = results.get(seg, seg)
            reconstructed = _reconstruct_mixed(segments, seg_translations)
            results[orig_text] = reconstructed

        # 任务完成，清理断点文件
        if task_id:
            from services.checkpoint import delete_checkpoint
            delete_checkpoint(task_id)

        return results

    finally:
        if _close_db:
            db.close()


# ═══════════════════════════════════════════
# 主翻译函数
# ═══════════════════════════════════════════

def translate(text: str, target_lang: str = "Chinese", source_lang: str = "auto", save_to_memory: bool = True, db: Optional[Session] = None, cancel_event=None, user_id: int = None) -> str:
    """文本翻译。"""
    _close_db = db is None
    if _close_db:
        db = SessionLocal()

    _check_engine_reload()

    # ── 多模型路由 ──
    try:
        from services.model_router import get_model_for_translation
        routed_model = get_model_for_translation(source_lang, target_lang, "", [text])
    except Exception:
        routed_model = None

    try:
        # 0. Redis 翻译缓存（最快）
        from services.cache import cache_get, cache_set, cache_get_normalized, cache_fuzzy_get
        cached = cache_get(source_lang, target_lang, text)
        if cached:
            logger.info(f"Redis cache hit: {text[:50]}...")
            return cached

        # 0.5 规范化缓存 + 模糊匹配（exact match miss 后回退）
        cached = cache_get_normalized(source_lang, target_lang, text)
        if cached:
            logger.info(f"Normalized cache hit: {text[:50]}...")
            cache_set(source_lang, target_lang, text, cached)
            return cached
        cached = cache_fuzzy_get(source_lang, target_lang, text)
        if cached:
            cache_set(source_lang, target_lang, text, cached)
            return cached

        # 1. 术语替换
        text = apply_terms(text, target_lang, db, user_id=user_id)

        # 2. 数据库翻译记忆
        cached = query_memory(text, source_lang, target_lang, db, user_id=user_id)
        if cached:
            logger.info(f"Memory hit for text: {text[:50]}...")
            cache_set(source_lang, target_lang, text, cached)
            return cached

        # 2.3 词级记忆查询
        from services.memory import query_words, apply_word_memory
        word_map = query_words(text, source_lang, target_lang, db, user_id=user_id)
        if word_map:
            text = apply_word_memory(text, word_map)

        # 2.5 Placeholder 保护：替换 URL/Email/代码等为占位符
        from translation import protect_text, recover_text
        protected_text, placeholder_map = protect_text(text)

        # 3. 调用翻译引擎（发送受保护的文本）
        translate_input = protected_text if placeholder_map else text
        result = translator_engine.translate(translate_input, target_lang, source_lang, cancel_event=cancel_event, model=routed_model)

        # 3.5 恢复占位符
        if placeholder_map:
            result = recover_text(result, placeholder_map)

        # 4. 术语验证：检查翻译结果中术语是否生效
        from services.memory import verify_terms_applied
        missing_terms = verify_terms_applied(result, target_lang, db, user_id=user_id)
        if missing_terms:
            logger.warning(f"术语未生效: {missing_terms}")

        # 5. 写入缓存 + 记忆库（验证通过才缓存）
        if _validate_output(text, result, target_lang):
            cache_set(source_lang, target_lang, text, result)
            if save_to_memory:
                save_memory(text, source_lang, target_lang, result, db, user_id=user_id)
        else:
            logger.warning(f"[输出验证] 翻译结果未通过验证，不缓存: src={text[:50]}... → {result[:50]}...")

        return result

    finally:
        if _close_db:
            db.close()


# ═══════════════════════════════════════════
# TXT 文件翻译
# ═══════════════════════════════════════════

def process_txt_task(input_path: str, output_path: str, target_lang: str,
                     cancel_event=None, pause_check=None, user_id=None,
                     progress_callback=None) -> None:
    with open(input_path, "r", encoding="utf-8") as f:
        content = f.read()

    if not content.strip():
        logger.warning("输入文件为空")
        with open(output_path, "w", encoding="utf-8") as f:
            f.write("")
        return

    if len(content) > 2000:
        chunks = split_chunks(content, max_length=2000)
        translated_parts = []

        for i, chunk in enumerate(chunks):
            if pause_check:
                pause_check()
            if cancel_event and cancel_event.is_set():
                raise Exception("任务已取消")
            logger.info(f"翻译分块 {i + 1}/{len(chunks)}")
            translated_parts.append(
                translate(chunk, target_lang, "auto", save_to_memory=False,
                          cancel_event=cancel_event, user_id=user_id)
            )
            if progress_callback:
                progress_callback(i + 1, len(chunks), "TXT分块")

        translated = "\n\n".join(translated_parts)
    else:
        translated = translate(content, target_lang, "auto", save_to_memory=False,
                               cancel_event=cancel_event, user_id=user_id)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(translated)