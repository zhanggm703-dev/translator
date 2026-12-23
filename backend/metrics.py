# Organization: zhanggaoming
"""
翻译引擎调用指标记录 — 线程安全
"""
import time
import threading
import uuid
from loguru import logger

_ollama_calls: list = []
_vllm_calls: list = []
_lock = threading.Lock()
_MAX_RECORDS = 1000
_SHARED_METRICS_DB = 2


def _record_shared(engine: str, elapsed: float):
    """将 worker 进程指标写入 Redis，供 API 进程跨进程读取。"""
    try:
        import os
        import redis
        client = redis.Redis(
            host=os.getenv("REDIS_HOST", "redis"),
            port=int(os.getenv("REDIS_PORT", "6379")),
            db=_SHARED_METRICS_DB,
            socket_connect_timeout=1,
            socket_timeout=1,
            decode_responses=True,
        )
        key = f"translator:engine:{engine}:recent"
        now = time.time()
        client.zadd(key, {f"{float(elapsed)}:{uuid.uuid4().hex}": now})
        client.zremrangebyscore(key, 0, now - 86400)
        client.expire(key, 172800)
    except Exception as exc:
        logger.debug(f"[Metrics] 共享指标写入失败: {exc}")


def record_ollama_call(elapsed: float):
    with _lock:
        _ollama_calls.append((time.time(), elapsed))
        if len(_ollama_calls) > _MAX_RECORDS:
            _ollama_calls[:] = _ollama_calls[-(_MAX_RECORDS // 2):]
    logger.debug(f"[Metrics] Ollama 调用耗时: {elapsed:.2f}s")
    _record_shared("ollama", elapsed)


def record_vllm_call(elapsed: float):
    with _lock:
        _vllm_calls.append((time.time(), elapsed))
        if len(_vllm_calls) > _MAX_RECORDS:
            _vllm_calls[:] = _vllm_calls[-(_MAX_RECORDS // 2):]
    logger.debug(f"[Metrics] vLLM 调用耗时: {elapsed:.2f}s")
    _record_shared("vllm", elapsed)


def _shared_summary(engine: str):
    try:
        import os
        import redis
        client = redis.Redis(
            host=os.getenv("REDIS_HOST", "redis"),
            port=int(os.getenv("REDIS_PORT", "6379")),
            db=_SHARED_METRICS_DB,
            socket_connect_timeout=1,
            socket_timeout=1,
            decode_responses=True,
        )
        values = client.zrange(f"translator:engine:{engine}:recent", 0, -1, withscores=True)
        now = time.time()
        values = [(member, score) for member, score in values if now - float(score) <= 86400]
        elapsed_values = [float(member.split(":", 1)[0]) for member, _ in values]
        if elapsed_values:
            return len(elapsed_values), sum(elapsed_values) / len(elapsed_values)
    except Exception as exc:
        logger.debug(f"[Metrics] 共享指标读取失败: {exc}")
    return 0, 0


def get_metrics():
    """返回最近的指标摘要（线程安全）"""
    with _lock:
        ollama = list(_ollama_calls)
        vllm = list(_vllm_calls)

    o_count, o_shared_avg = _shared_summary("ollama")
    v_count, v_shared_avg = _shared_summary("vllm")
    o_local = ollama[-100:]
    v_local = vllm[-100:]
    o_avg = o_shared_avg or (sum(e[1] for e in o_local) / max(len(o_local), 1) if o_local else 0)
    v_avg = v_shared_avg or (sum(e[1] for e in v_local) / max(len(v_local), 1) if v_local else 0)

    return {
        "ollama": {"recent_calls": o_count or len(ollama), "avg_elapsed": round(o_avg, 2)},
        "vllm": {"recent_calls": v_count or len(vllm), "avg_elapsed": round(v_avg, 2)},
    }
