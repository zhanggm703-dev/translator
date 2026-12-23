# Organization: zhanggaoming
"""
速率限制（令牌桶）— 线程安全
"""
import time
import threading
from collections import defaultdict
from fastapi import Request, HTTPException

RATE_LIMIT = 60  # 每秒最大请求数
_CLEANUP_INTERVAL = 300  # 每 5 分钟清理一次过期桶
_buckets: dict = {}
_lock = threading.Lock()
_last_cleanup = time.time()


def _cleanup_expired():
    """清理超过 10 分钟无活动的桶，防止内存泄漏。"""
    global _last_cleanup
    now = time.time()
    if now - _last_cleanup < _CLEANUP_INTERVAL:
        return
    _last_cleanup = now
    cutoff = now - 600
    expired = [k for k, v in _buckets.items() if v["last"] < cutoff]
    for k in expired:
        del _buckets[k]


def rate_limit_middleware(request: Request):
    client_ip = request.client.host if request.client else "127.0.0.1"

    with _lock:
        _cleanup_expired()
        bucket = _buckets.get(client_ip)
        if bucket is None:
            bucket = {"tokens": float(RATE_LIMIT), "last": time.time()}
            _buckets[client_ip] = bucket

        now = time.time()
        elapsed = now - bucket["last"]
        bucket["tokens"] = min(RATE_LIMIT, bucket["tokens"] + elapsed * RATE_LIMIT)
        bucket["last"] = now

        if bucket["tokens"] < 1:
            raise HTTPException(429, "请求过于频繁，请稍后再试")

        bucket["tokens"] -= 1
