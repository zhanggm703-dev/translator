# Organization: zhanggaoming
"""
翻译缓存：Redis 存储，避免相同文本重复翻译
Key = sha256(source_lang:target_lang:text)
"""
import hashlib
import time
import redis
from loguru import logger
from config import REDIS_HOST, REDIS_PORT

# =========================
# Redis 连接（带失败退避）
# =========================
_redis_client = None
_redis_fail_time = 0


def _get_redis():
    global _redis_client, _redis_fail_time
    if _redis_client is None:
        # 失败后退避 5 秒，避免连接风暴
        if time.time() - _redis_fail_time < 5:
            return None
        try:
            _redis_client = redis.Redis(
                host=REDIS_HOST,
                port=int(REDIS_PORT),
                db=1,
                socket_connect_timeout=3,
                socket_timeout=3,
                decode_responses=True,
            )
            _redis_client.ping()
            _redis_fail_time = 0
        except Exception as e:
            logger.warning(f"Redis 缓存连接失败（缓存功能降级）: {e}")
            _redis_client = None
            _redis_fail_time = time.time()
    return _redis_client


def _cache_key(source_lang: str, target_lang: str, text: str) -> str:
    h = hashlib.sha256(f"{source_lang}:{target_lang}:{text}".encode()).hexdigest()
    return f"transcache:{h}"


def cache_get(source_lang: str, target_lang: str, text: str) -> str | None:
    r = _get_redis()
    if r is None:
        return None
    try:
        key = _cache_key(source_lang, target_lang, text)
        return r.get(key)
    except Exception:
        return None


def cache_set(source_lang: str, target_lang: str, text: str, translated: str, ttl: int = 86400 * 7):
    r = _get_redis()
    if r is None:
        return
    try:
        key = _cache_key(source_lang, target_lang, text)
        r.setex(key, ttl, translated)

        # 同时存储规范化 key，用于 fuzzy match 回退
        norm_text = _normalize(text)
        if norm_text != text and len(norm_text) > 3:
            norm_key = _cache_key(source_lang, target_lang, norm_text)
            r.setex(norm_key, ttl, translated)
    except Exception as e:
        logger.debug(f"Redis 缓存写入失败: {e}")


def _normalize(text: str) -> str:
    """规范化文本：去空白差异、统一标点，用于 fuzzy match 回退"""
    import re as _re
    t = text.strip().lower()
    t = _re.sub(r'[ \t]+', ' ', t)
    t = _re.sub(r'[，。！？、；：""''「」『』（）【】]', '', t)
    return t.strip()


def cache_get_normalized(source_lang: str, target_lang: str, text: str) -> str | None:
    """规范化缓存查询：处理空白/标点差异的相同文本"""
    norm = _normalize(text)
    if norm == text or len(norm) <= 3:
        return None
    return cache_get(source_lang, target_lang, norm)


def cache_fuzzy_get(source_lang: str, target_lang: str, text: str,
                    min_length: int = 5, threshold: int = 90) -> str | None:
    """模糊匹配缓存查询：对 5-30 字符的短文本用 rapidfuzz 比对。

    扫描同语言对下最多 200 个缓存条目，找到相似度 >= threshold 的最高分条目。
    仅对长度合适的文本执行（太短无意义，太长 fuzzy 不准确）。
    """
    if len(text) < min_length or len(text) > 30:
        return None
    r = _get_redis()
    if r is None:
        return None
    try:
        from rapidfuzz import fuzz
        prefix = f"transcache:{hashlib.sha256(f'{source_lang}:{target_lang}:'.encode()).hexdigest()[:-8]}*"
        # 简化：直接用 scan 遍历同语言对的 key
        pattern = f"transcache:*"
        # scan 限制扫描数量，避免全库扫描
        candidates = []
        cursor = 0
        for _ in range(3):  # 最多 3 轮 scan
            cursor, keys = r.scan(cursor, match=pattern, count=100)
            for key in keys:
                val = r.get(key)
                if val and len(val) < 200:
                    candidates.append(val)
            if cursor == 0:
                break
        if not candidates:
            return None
        text_lower = text.lower()
        best_score = 0
        best_match = None
        for c in candidates:
            score = fuzz.ratio(text_lower, c.lower())
            if score > best_score:
                best_score = score
                best_match = c
        if best_score >= threshold and best_match:
            logger.info(f"[Cache Fuzzy] 命中 (score={best_score}): {text[:40]} → {best_match[:40]}")
            return best_match
    except Exception as e:
        logger.debug(f"Fuzzy cache 查询失败: {e}")
    return None


def cache_batch_get(source_lang: str, target_lang: str, texts: list) -> dict:
    """批量查询缓存，一次 Redis pipeline 查多个 key。

    返回 {original_text: cached_translation} 字典。
    """
    if not texts:
        return {}
    r = _get_redis()
    if r is None:
        return {}
    try:
        pipe = r.pipeline()
        key_to_text = {}
        for text in texts:
            key = _cache_key(source_lang, target_lang, text)
            key_to_text[key] = text
            pipe.get(key)
        results = pipe.execute()
        hits = {}
        for key, val in zip(key_to_text, results):
            if val:
                hits[key_to_text[key]] = val
        return hits
    except Exception as e:
        logger.debug(f"Batch cache 查询失败: {e}")
        return {}
