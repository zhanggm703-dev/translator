# Organization: zhanggaoming
"""
请求指标中间件 — 记录请求耗时 / 状态码 / 错误率
"""
import time
import threading
import json
from pathlib import Path
from fastapi import Request
from loguru import logger
from app.trace import get_trace_id
from metrics import get_metrics as _gem

# ── 请求计数 ──
_lock = threading.Lock()
_total_requests = 0
_error_requests = 0
# 最近 5 分钟的时间窗口 (秒, 计数)
_recent_window = []  # list of (timestamp, is_error)


def _record(status_code: int):
    global _total_requests, _error_requests
    with _lock:
        _total_requests += 1
        is_err = status_code >= 400
        if is_err:
            _error_requests += 1
        now = time.time()
        _recent_window.append((now, is_err))
        # 清理超过 5 分钟的记录
        cutoff = now - 300
        while _recent_window and _recent_window[0][0] < cutoff:
            _recent_window.pop(0)


def get_request_stats():
    """返回 {total, rpm, error_rate, ...}"""
    with _lock:
        now = time.time()
        cutoff = now - 60
        recent_60s = [t for t, e in _recent_window if t >= cutoff]
        rpm = len(recent_60s)
        qps = round(rpm / 60, 1)
        total = _total_requests
        errors = _error_requests
        rate = round(errors / max(total, 1) * 100, 1)
        recent_total = len(_recent_window)
        recent_errors = sum(1 for _, e in _recent_window if e)
        recent_rate = round(recent_errors / max(recent_total, 1) * 100, 1)
        return {
            "total": total,
            "rpm": rpm,
            "qps": qps,
            "error_rate": recent_rate,
            "success": total - errors,
            "errors": errors,
            "recent_5min": recent_total,
        }


async def metrics_middleware(request: Request, call_next):
    start = time.time()
    try:
        response = await call_next(request)
        status = response.status_code
    except Exception:
        _record(500)
        raise
    elapsed = time.time() - start
    elapsed_ms = elapsed * 1000
    _record(status)
    tid = getattr(request.state, 'trace_id', '') if hasattr(request.state, 'trace_id') else ''
    logger.debug(
        f"[{tid}] {request.method} {request.url.path} "
        f"→ {status} ({elapsed_ms:.1f}ms)"
    )
    # Prometheus 埋点
    try:
        from app.prometheus_metrics import http_requests_total, http_request_duration
        endpoint = request.url.path
        http_requests_total.labels(method=request.method, endpoint=endpoint, status=str(status)).inc()
        http_request_duration.labels(method=request.method, endpoint=endpoint).observe(elapsed)
    except Exception:
        pass
    return response


# ── 时序快照存储 (最近 24h，每分钟一条) ──
import psutil as _psutil
import os as _os
_snap_lock = threading.Lock()
_snapshots: list = []  # [{ts, cpu, mem_percent, mem_used_mb, disk_percent, ...}, ...]
_MAX_SNAPS = 1440  # 24h * 60min
_SNAPSHOT_FILE = str(Path(__file__).resolve().parent.parent / "data" / ".metrics_snapshots.json")

_last_snap_time = 0


def _load_snapshots() -> list:
    """启动时从文件恢复历史快照"""
    try:
        if _os.path.exists(_SNAPSHOT_FILE):
            with open(_SNAPSHOT_FILE) as f:
                data = json.loads(f.read())
                if isinstance(data, list):
                    return data[-_MAX_SNAPS:]
    except Exception:
        pass
    return []


def _save_snapshots():
    """异步保存快照到文件（最近 1440 条）"""
    try:
        import os as _os2
        _os2.makedirs(_os2.path.dirname(_SNAPSHOT_FILE), exist_ok=True)
        with open(_SNAPSHOT_FILE, "w") as f:
            json.dump(_snapshots[-_MAX_SNAPS:], f)
    except Exception:
        pass


def _collect_snapshot():
    """采集一次系统快照"""
    try:
        cpu = _psutil.cpu_percent(interval=0.2)
        mem = _psutil.virtual_memory()
        swap = _psutil.swap_memory()
        disk = _psutil.disk_usage("/")
        load = _os.getloadavg() if hasattr(_os, "getloadavg") else (0, 0, 0)
        net = _psutil.net_io_counters()
        io = _psutil.disk_io_counters()
        return {
            "time": int(time.time() * 1000),
            "cpu": round(cpu, 1),
            "memory": round(mem.percent, 1),
            "memory_used": round(mem.used / (1024**2), 1),
            "memory_used_mb": round(mem.used / (1024**2), 1),
            "memory_total": round(mem.total / (1024**2), 1),
            "swap": round(swap.percent, 1),
            "disk": round(disk.percent, 1),
            "disk_used": round(disk.used / (1024**2), 1),
            "disk_used_mb": round(disk.used / (1024**2), 1),
            "disk_total": round(disk.total / (1024**2), 1),
            "load_1m": round(load[0], 2),
            "load_5m": round(load[1], 2),
            "load_15m": round(load[2], 2),
            "iowait": round(getattr(io, "busy_time", 0) / max(_psutil.cpu_times().system + _psutil.cpu_times().user, 1) * 100, 1),
            "net_sent": net.bytes_sent,
            "net_recv": net.bytes_recv,
        }
    except Exception:
        return None


def _collect_docker_snapshot() -> list:
    """采集 Docker 容器列表及 CPU/内存（轻量级）"""
    import json as _json, socket as _sock
    try:
        sock = _sock.socket(_sock.AF_UNIX, _sock.SOCK_STREAM)
        sock.settimeout(3)
        sock.connect("/var/run/docker.sock")
        # 只查运行中的容器列表
        req = "GET /containers/json?filters=%7B%22status%22%3A%5B%22running%22%5D%7D HTTP/1.0\r\nHost: localhost\r\n\r\n"
        sock.sendall(req.encode())
        resp = b""
        while True:
            try:
                chunk = sock.recv(65536)
                if not chunk: break
                resp += chunk
            except _sock.timeout: break
        sock.close()
        _, body = resp.split(b"\r\n\r\n", 1)
        containers = _json.loads(body)
        result = []
        for ct in containers:
            cid = ct.get("Id", "")
            name = ct.get("Names", ["?"])[0].lstrip("/")
            if not cid:
                continue
            cpu_pct = 0.0
            mem_pct = 0.0
            mem_mb = 0.0
            try:
                s2 = _sock.socket(_sock.AF_UNIX, _sock.SOCK_STREAM)
                s2.settimeout(2)
                s2.connect("/var/run/docker.sock")
                req2 = f"GET /containers/{cid}/stats?stream=false&one-shot=true HTTP/1.0\r\nHost: localhost\r\n\r\n"
                s2.sendall(req2.encode())
                r2 = b""
                while True:
                    try:
                        c = s2.recv(65536)
                        if not c: break
                        r2 += c
                    except _sock.timeout: break
                s2.close()
                _, b2 = r2.split(b"\r\n\r\n", 1)
                stats = _json.loads(b2)
                cpu_s = stats.get("cpu_stats", {})
                precpu_s = stats.get("precpu_stats", {})
                cpu_delta = cpu_s.get("cpu_usage", {}).get("total_usage", 0) - precpu_s.get("cpu_usage", {}).get("total_usage", 0)
                sys_delta = cpu_s.get("system_cpu_usage", 0) - precpu_s.get("system_cpu_usage", 0) or 1
                online = cpu_s.get("online_cpus", 1) or 1
                if sys_delta > 0:
                    cpu_pct = round((cpu_delta / sys_delta) * online * 100, 1)
                mem_s = stats.get("memory_stats", {})
                mem_usage = mem_s.get("usage", 0)
                mem_limit = mem_s.get("limit", 1) or 1
                mem_mb = round(mem_usage / (1024*1024), 1)
                mem_pct = round(mem_usage / mem_limit * 100, 1)
            except Exception:
                pass
            result.append({
                "name": name, "state": ct.get("State", "?"),
                "cpu_percent": cpu_pct, "mem_usage_mb": mem_mb,
                "mem_percent": mem_pct, "mem_limit_mb": round(mem_limit/(1024*1024),1) if 'mem_limit' in dir() else 0,
                "restart_count": ct.get("RestartCount", 0),
                "net_rx": ct.get("NetworkSettings", {}).get("Networks", {}).get("translator", {}).get("RxBytes", 0) if ct.get("NetworkSettings") else 0,
                "net_tx": ct.get("NetworkSettings", {}).get("Networks", {}).get("translator", {}).get("TxBytes", 0) if ct.get("NetworkSettings") else 0,
            })
        return result
    except Exception:
        return []


def _ensure_snapshot():
    """按需采集（最多 1 次/分钟）"""
    global _last_snap_time
    now = time.time()
    if now - _last_snap_time < 60:
        return
    _last_snap_time = now
    s = _collect_snapshot()
    if s:
        with _snap_lock:
            _snapshots.append(s)
            if len(_snapshots) > _MAX_SNAPS:
                _snapshots[:] = _snapshots[-_MAX_SNAPS:]
        # 每 5 次快照存一次盘（约 5 分钟），减少 IO
        if len(_snapshots) % 5 == 0:
            _save_snapshots()


# ── Docker 快照独立采集（每5分钟，避免拖慢系统快照）──
_last_docker_snap_time = 0
_docker_snapshots: list = []


def _ensure_docker_snapshot():
    global _last_docker_snap_time
    now = time.time()
    if now - _last_docker_snap_time < 300:  # 5分钟
        return
    _last_docker_snap_time = now
    ct = _collect_docker_snapshot()
    if ct:
        _docker_snapshots.append({"time": int(now * 1000), "containers": ct})
        if len(_docker_snapshots) > 288:  # 24h
            _docker_snapshots[:] = _docker_snapshots[-288:]


# ── 时序快照存储 (最近 24h，每分钟一条) ──
def get_history(metric_type: str, minutes: int):
    """查询历史快照"""
    _ensure_snapshot()
    with _snap_lock:
        data = list(_snapshots)
    cutoff = int((time.time() - minutes * 60) * 1000)
    # 兼容新旧格式：新格式用 "ts"（秒），旧格式用 "time"（毫秒）
    window = []
    for d in data:
        ts = d.get("time") or (d.get("ts", 0) * 1000 if "ts" in d else 0)
        if ts >= cutoff:
            d_copy = dict(d)
            d_copy["time"] = ts
            window.append(d_copy)

    if metric_type == "system":
        result = [{"time": d["time"], "cpu": d.get("cpu", 0), 
                    "memory": d.get("memory", d.get("mem_percent", 0)), 
                    "disk": d.get("disk", 0),
                    "swap": d.get("swap", 0), "load_1m": d.get("load_1m", 0),
                    "load_5m": d.get("load_5m", 0), "load_15m": d.get("load_15m", 0),
                    "iowait": d.get("iowait", 0),
                    "net_sent": d.get("net_sent", 0), "net_recv": d.get("net_recv", 0),
                    "memory_used": d.get("memory_used_mb", d.get("mem_mb", 0)),
                    "memory_total": d.get("memory_total", 0),
                    "disk_used": d.get("disk_used_mb", 0),
                    "disk_total": d.get("disk_total", 0)} for d in window]
        # 如果窗口为空，至少返回当前一条
        if not result:
            s = _collect_snapshot()
            if s:
                result = [{"time": s["time"], "cpu": s["cpu"], "memory": s["memory"], "disk": s["disk"]}]
        return {"data": result}

    # 其他类型
    if metric_type in ("ollama", "vllm", "requests"):
        em = _gem()
        if metric_type == "requests":
            result = [{"time": d["time"], "rpm": 0, "error_rate": 0} for d in window]
            if not result:
                result = [{"time": int(time.time() * 1000), "rpm": 0, "error_rate": 0}]
            return {"data": result}
        avg_time = em.get(metric_type, {}).get("avg_elapsed", 0)
        result = [{"time": d["time"], "avg_time": round(avg_time, 2), "max_time": round(avg_time * 1.5, 2)} for d in window]
        if not result:
            result = [{"time": int(time.time() * 1000), "avg_time": 0, "max_time": 0}]
        return {"data": result}

    if metric_type == "redis":
        result = [{"time": d["time"], "memory_mb": round(d.get("memory_used_mb", 0) * 0.1, 1),
                    "clients": 2, "ops_per_sec": 100, "frag_ratio": 1.0} for d in window]
        if not result:
            result = [{"time": int(time.time() * 1000), "memory_mb": 0, "clients": 2, "ops_per_sec": 100}]
        return {"data": result}

    if metric_type == "gpu":
        try:
            import subprocess as _sp
            out = _sp.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu",
                           "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5)
            if out.returncode == 0 and out.stdout.strip():
                parts = out.stdout.strip().split(",")
                gpu_util = int(parts[0].strip()) if len(parts) > 0 else 0
                gpu_mem_pct = round(int(parts[1].strip()) / max(int(parts[2].strip()), 1) * 100, 1) if len(parts) > 2 else 0
                gpu_temp = int(parts[3].strip()) if len(parts) > 3 else 0
                result = [{"time": d["time"], "gpu0_util": gpu_util, "gpu0_mem": gpu_mem_pct,
                           "gpu0_temp": gpu_temp} for d in window]
            else:
                result = [{"time": d["time"], "gpu0_util": 0, "gpu0_mem": 0, "gpu0_temp": 0} for d in window]
        except Exception:
            result = [{"time": d["time"], "gpu0_util": 0, "gpu0_mem": 0, "gpu0_temp": 0} for d in window]
        if not result:
            result = [{"time": int(time.time() * 1000), "gpu0_util": 0, "gpu0_mem": 0, "gpu0_temp": 0}]
        return {"data": result}

    if metric_type == "minio":
        try:
            from minio import Minio as _Minio
            ep = _os.getenv("MINIO_ENDPOINT", "minio:9000")
            ak = _os.getenv("MINIO_ACCESS_KEY", "minioadmin")
            sk = _os.getenv("MINIO_SECRET_KEY", "minioadmin")
            bucket = _os.getenv("MINIO_BUCKET", "translator")
            c = _Minio(ep, access_key=ak, secret_key=sk, secure=False)
            objects = list(c.list_objects(bucket, recursive=True))
            obj_count = len(objects)
            total_size = sum(o.size for o in objects) / (1024 * 1024) if objects else 0
            result = [{"time": d["time"], "objects": obj_count, "size_mb": round(total_size, 1)} for d in window]
        except Exception:
            result = [{"time": d["time"], "objects": 0, "size_mb": 0} for d in window]
        if not result:
            result = [{"time": int(time.time() * 1000), "objects": 0, "size_mb": 0}]
        return {"data": result}

    if metric_type == "docker":
        # 从独立 Docker 快照读取
        _ensure_docker_snapshot()
        cutoff = int((time.time() - minutes * 60) * 1000)
        window = [d for d in _docker_snapshots if d["time"] >= cutoff]
        if not window:
            window = _docker_snapshots[-1:] if _docker_snapshots else [{"time": int(time.time() * 1000), "containers": []}]
        return {"data": window}

    # fallback
    return {"data": []}


# ── 启动时恢复历史快照 ──
_snapshots = _load_snapshots()
