# Organization: zhanggaoming
"""
翻译记忆向量搜索：用 sentence-transformers 做语义相似度匹配

使用本地缓存模型，不自动从网络下载（适配纯内网部署）。
"""
import os as _os
import re
import threading
import numpy as np
from loguru import logger
from typing import Optional, List, Tuple

# 模型路径：优先环境变量，其次默认本地路径
_EMBEDDING_MODEL_PATH = _os.getenv(
    "EMBEDDING_MODEL_PATH",
    "/app/models/all-MiniLM-L6-v2"
)

_embedding_model = None
_model_lock = threading.Lock()
_model_is_multilingual: bool | None = None  # None=未检测, True=多语言, False=仅英语
# 编码结果缓存：key -> embedding
_encode_cache: dict = {}
_cache_lock = threading.Lock()
_CACHE_MAX = 500


def _detect_cjk(text: str) -> bool:
    """检测文本是否包含 CJK 字符（中日韩）"""
    return bool(re.search(r"[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff\uac00-\ud7af]", text))


def _get_model():
    """延迟加载本地 sentence-transformers 模型（不联网下载）"""
    global _embedding_model, _model_is_multilingual
    if _embedding_model is not None:
        return _embedding_model

    with _model_lock:
        if _embedding_model is not None:
            return _embedding_model

        try:
            from sentence_transformers import SentenceTransformer

            if _os.path.isdir(_EMBEDDING_MODEL_PATH):
                _embedding_model = SentenceTransformer(_EMBEDDING_MODEL_PATH)
                logger.info(f"Embedding 模型加载完成: {_EMBEDDING_MODEL_PATH}")

                # 检测模型语言支持：检查模型名/路径判断是否多语言
                _model_is_multilingual = _detect_model_multilingual()
                if _model_is_multilingual:
                    logger.info("Embedding 模型支持多语言")
                else:
                    logger.info("Embedding 模型仅支持英语，CJK 文本将跳过向量搜索")
            else:
                logger.warning(
                    f"Embedding 模型路径不存在: {_EMBEDDING_MODEL_PATH}，"
                    f"使用 fuzzy 匹配回退。将模型放到此路径或设置 EMBEDDING_MODEL_PATH 环境变量。"
                )
                return None

        except ImportError:
            logger.warning("sentence-transformers 未安装，使用 fuzzy 匹配回退")
            return None
        except Exception as e:
            logger.warning(f"Embedding 模型加载失败: {e}，使用 fuzzy 匹配回退")
            return None

    return _embedding_model


def _detect_model_multilingual() -> bool:
    """检测模型是否支持多语言。
    
    通过检查模型目录中的 config.json 或 tokenizer 配置来判断。
    MiniLM-L6-v2 是英语单语模型，paraphrase-multilingual-* 是多语言模型。
    """
    import json
    model_path = _EMBEDDING_MODEL_PATH

    # 方法1：检查模型路径名
    path_lower = model_path.lower()
    if "multilingual" in path_lower:
        return True

    # 方法2：读取 config.json 检查
    config_path = _os.path.join(model_path, "config.json")
    if _os.path.isfile(config_path):
        try:
            with open(config_path) as f:
                cfg = json.load(f)
            # MiniLM-L6-v2 的 architectures 只有 BertModel
            # 检查是否有语言相关的配置字段
            if cfg.get("_name_or_path", "").lower().find("multilingual") >= 0:
                return True
        except Exception:
            pass

    # 方法3：检查 tokenizer 词汇表大小
    # MiniLM-L6-v2 vocab_size=30522, multilingual 版本 vocab_size ≈ 119547
    tokenizer_config = _os.path.join(model_path, "tokenizer_config.json")
    if _os.path.isfile(tokenizer_config):
        try:
            with open(tokenizer_config) as f:
                tcfg = json.load(f)
            if tcfg.get("vocab_size", 0) > 50000:
                return True
        except Exception:
            pass

    return False


def encode_texts(texts: List[str]) -> Optional[np.ndarray]:
    """批量编码文本为向量（带缓存）"""
    model = _get_model()
    if not model or not texts:
        return None

    # 检查缓存
    cached = []
    uncached_indices = []
    for i, t in enumerate(texts):
        with _cache_lock:
            if t in _encode_cache:
                cached.append((i, _encode_cache[t]))
            else:
                uncached_indices.append(i)

    if not uncached_indices:
        return np.array([v for _, v in sorted(cached, key=lambda x: x[0])])

    uncached_texts = [texts[i] for i in uncached_indices]
    try:
        new_embeddings = model.encode(uncached_texts, normalize_embeddings=True, show_progress_bar=False)

        # 写入缓存
        with _cache_lock:
            for idx, emb in zip(uncached_indices, new_embeddings):
                text = texts[idx]
                _encode_cache[text] = emb
            # 限制缓存大小
            while len(_encode_cache) > _CACHE_MAX:
                _encode_cache.pop(next(iter(_encode_cache)))

        # 合并缓存和新编码结果
        cached_idxs = {idx for idx, _ in cached}
        all_embeddings = []
        new_idx = 0
        for i in range(len(texts)):
            if i in cached_idxs:
                with _cache_lock:
                    all_embeddings.append(_encode_cache[texts[i]])
            else:
                all_embeddings.append(new_embeddings[new_idx])
                new_idx += 1

        return np.array(all_embeddings)

    except Exception as e:
        logger.warning(f"文本编码失败: {e}")
        return None


def find_best_match(query_text: str, candidates: List[Tuple[str, str]], threshold: float = 0.85) -> Optional[str]:
    """
    在候选列表中找与 query 最相似的译文
    candidates: [(原文, 译文), ...]
    
    安全策略：
    1. 英语单语模型遇到 CJK 文本 → 直接跳过（避免随机噪声匹配）
    2. embedding 结果需通过长度比例验证（source/candidate 长度差不超过 3x）
    """
    if not candidates:
        return None

    model = _get_model()
    if not model:
        return None

    # 英语单语模型对 CJK 文本编码为随机噪声，直接跳过
    if _detect_cjk(query_text) and _model_is_multilingual is False:
        logger.debug("CJK 文本 + 英语单语模型 → 跳过 embedding，回退 fuzzy")
        return None

    # 限制候选数，避免超大记忆库 OOM
    MAX_CANDIDATES = 200
    if len(candidates) > MAX_CANDIDATES:
        candidates = candidates[:MAX_CANDIDATES]

    try:
        all_texts = [query_text] + [c[0] for c in candidates]
        embeddings = encode_texts(all_texts)
        if embeddings is None or len(embeddings) < 2:
            return None

        query_vec = embeddings[0]
        candidate_vecs = embeddings[1:]
        similarities = np.dot(candidate_vecs, query_vec)

        best_idx = int(np.argmax(similarities))
        best_score = float(similarities[best_idx])

        if best_score >= threshold:
            candidate_text = candidates[best_idx][0]
            # 长度比例验证：原文和候选长度差不超过 3 倍，杜绝"安全培训→該当の有無"类假匹配
            qlen = len(query_text)
            clen = len(candidate_text)
            if qlen > 0 and clen > 0:
                ratio = max(qlen, clen) / min(qlen, clen)
                if ratio > 3.0:
                    logger.debug(f"Embedding 结果被长度比例拒绝: "
                                 f"qlen={qlen} clen={clen} ratio={ratio:.1f}")
                    return None

            logger.debug(f"Embedding 命中: score={best_score:.3f}, text={query_text[:50]}...")
            return candidates[best_idx][1]

    except Exception as e:
        logger.warning(f"向量搜索失败: {e}")

    return None
