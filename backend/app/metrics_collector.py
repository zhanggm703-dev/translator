# Organization: zhanggaoming
"""
后台指标采集器 — 独立线程定时采样，API 只读缓存。

每 5s 采集一次系统 + Ollama + Redis + GPU + Docker。
历史数据保留 1 小时（720 个采样点）。
"""
import os
import time
import json
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from loguru import logger

# ── 缓存 ──
_snapshot = {}          # 最新快照
_history = []           # 历史快照 [{ts, cpu, mem%, mem_mb, disk%, rpm, ollama_avg, docker_containers, containers, ...}]
_lock = threading.Lock()
_MAX_HISTORY = 2880     # 24 小时 @ 5s 间隔
_CONTAINER_HISTORY = {}  # {container_name: [{ts, cpu, mem, ...}, ...]} 每容器独立历史
_MAX_CT_HISTORY = 17280 # 每容器最多 24 小时 @ 5s
_PERSIST_FILE = "/app/data/.metrics_snapshots.json"

# 不同指标使用不同刷新周期，避免慢速依赖拖累整轮采集。
_CACHE_TTL = {
    "system": 5,
    "gpu": 5,
    "ollama": 10,
    "redis": 10,
    "docker": 15,
    "minio": 300,
}
_component_cache = {}
_component_lock = threading.Lock()
_collector_started = False

# 上次 CPU 时间（用于 interval=0 的非阻塞采集）
_last_cpu_times = None
_last_counters = None


def _load_history():
    """启动时从文件恢复历史数据，兼容旧格式"""
    try:
        if os.path.exists(_PERSIST_FILE):
            with open(_PERSIST_FILE) as f:
                data = json.load(f)
                if isinstance(data, list):
                    clean = []
                    for h in data[-_MAX_HISTORY:]:
                        if not isinstance(h, dict):
                            continue
                        # 兼容旧格式：time → ts
                        if "ts" not in h and "time" in h:
                            ts_val = h["time"]
                            # 旧格式 time 可能是毫秒时间戳
                            if ts_val > 1e12:
                                ts_val = ts_val / 1000.0
                            h["ts"] = ts_val
                        if "ts" not in h:
                            continue
                        clean.append(h)
                    return clean
    except Exception:
        pass
    return []


def _save_history():
    """每 10 次采集持久化一次"""
    if not hasattr(_save_history, "_counter"):
        _save_history._counter = 0
    _save_history._counter += 1
    if _save_history._counter % 10 != 0:
        return
    try:
        os.makedirs(os.path.dirname(_PERSIST_FILE), exist_ok=True)
        tmp_file = _PERSIST_FILE + ".tmp"
        with _lock:
            payload = list(_history[-_MAX_HISTORY:])
        with open(tmp_file, "w") as f:
            json.dump(payload, f, separators=(",", ":"))
        os.replace(tmp_file, _PERSIST_FILE)
    except Exception:
        pass


def _collect_system():
    """采集系统指标（CPU/内存/磁盘/网络/IO）"""
    import psutil
    global _last_cpu_times, _last_counters

    cpu = psutil.cpu_percent(interval=0)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    net = _read_net_io()
    io = psutil.disk_io_counters()
    now_mono = time.monotonic()
    read_bytes = getattr(io, "read_bytes", 0) if io else 0
    write_bytes = getattr(io, "write_bytes", 0) if io else 0
    rx_rate = tx_rate = read_rate = write_rate = 0.0
    if _last_counters:
        elapsed = max(now_mono - _last_counters["time"], 0.1)
        rx_rate = max(0, net["rx"] - _last_counters["rx"]) / elapsed / (1024 ** 2)
        tx_rate = max(0, net["tx"] - _last_counters["tx"]) / elapsed / (1024 ** 2)
        read_rate = max(0, read_bytes - _last_counters["read"]) / elapsed / (1024 ** 2)
        write_rate = max(0, write_bytes - _last_counters["write"]) / elapsed / (1024 ** 2)
    _last_counters = {"time": now_mono, "rx": net["rx"], "tx": net["tx"],
                      "read": read_bytes, "write": write_bytes}

    return {
        "cpu_percent": cpu,
        "memory_percent": mem.percent,
        "memory_used_mb": round(mem.used / (1024 ** 2), 1),
        "memory_total_mb": round(mem.total / (1024 ** 2), 1),
        "disk_percent": disk.percent,
        "disk_used_mb": round(disk.used / (1024 ** 2), 1),
        "disk_total_mb": round(disk.total / (1024 ** 2), 1),
        "net_rx_mb": round(net["rx"] / (1024 ** 2), 1),
        "net_tx_mb": round(net["tx"] / (1024 ** 2), 1),
        "io_read_mb": round(read_bytes / (1024 ** 2), 1),
        "io_write_mb": round(write_bytes / (1024 ** 2), 1),
        "net_rx_rate_mbps": round(rx_rate, 3),
        "net_tx_rate_mbps": round(tx_rate, 3),
        "io_read_rate_mbps": round(read_rate, 3),
        "io_write_rate_mbps": round(write_rate, 3),
    }


def _read_net_io():
    """读取宿主机网络累计流量。读 /host-proc/1/net/dev（宿主机 init 进程的网络命名空间）。"""
    try:
        with open("/host-proc/1/net/dev") as f:
            for line in f:
                # 匹配物理网卡 (enp, ens, eth)，排除 lo
                if any(line.strip().startswith(p) for p in ("enp", "ens", "eth", "wlp", "wlo")):
                    parts = line.split()
                    if len(parts) >= 10:
                        return {"rx": int(parts[1]), "tx": int(parts[9])}
    except Exception:
        pass
    # 回退：容器视角
    try:
        import psutil
        n = psutil.net_io_counters()
        return {"rx": n.bytes_recv, "tx": n.bytes_sent}
    except Exception:
        return {"rx": 0, "tx": 0}


def _collect_ollama():
    """采集 Ollama 状态（tags 接口）"""
    try:
        import requests
        url = os.getenv("OLLAMA_URL", "http://ollama:11434/api/chat")
        base = url.rsplit("/api/", 1)[0]
        r = requests.get(f"{base}/api/tags", timeout=2)
        if r.status_code == 200:
            models = r.json().get("models", [])
            return {
                "available": True,
                "model": models[0].get("name", "?") if models else "?",
                "parameter_size": models[0].get("details", {}).get("parameter_size", "?") if models else "?",
            }
    except Exception:
        pass
    return {"available": False, "model": "?", "parameter_size": "?"}


def _collect_redis():
    """采集 Redis INFO"""
    try:
        import redis
        r = redis.Redis(host=os.environ.get("REDIS_HOST", "redis"), port=6379,
                        socket_connect_timeout=2, socket_timeout=2, decode_responses=True)
        r.ping()
        info = r.info()
        hits = int(info.get("keyspace_hits", 0))
        misses = int(info.get("keyspace_misses", 0))
        used = int(info.get("used_memory_rss", 0))
        alloc = max(int(info.get("used_memory", 1)), 1)
        return {
            "available": True,
            "version": info.get("redis_version", "?"),
            "used_memory_mb": round(int(info.get("used_memory", 0)) / (1024 * 1024), 1),
            "hit_rate": round(hits / max(hits + misses, 1) * 100, 1),
            "connected_clients": int(info.get("connected_clients", 0)),
            "fragmentation_ratio": round(used / alloc, 2),
            "ops_per_sec": int(info.get("instantaneous_ops_per_sec", 0)),
        }
    except Exception:
        return {"available": False}


def _collect_gpu():
    """采集 GPU（nvidia-smi 优先，/host-proc 兜底）"""
    import subprocess, os
    # 方案1: nvidia-smi
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=5
        )
        if out.returncode == 0 and out.stdout.strip():
            gpus = []
            for line in out.stdout.strip().split("\n"):
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 5:
                    gpus.append({
                        "name": parts[0],
                        "gpu_util": int(parts[1]) if parts[1].isdigit() else 0,
                        "mem_used_mb": int(parts[2]) if parts[2].isdigit() else 0,
                        "mem_total_mb": int(parts[3]) if parts[3].isdigit() else 0,
                        "temperature": int(parts[4]) if parts[4].isdigit() else 0,
                    })
            if gpus:
                g = gpus[0]
                g["mem_percent"] = round(g["mem_used_mb"] / max(g["mem_total_mb"], 1) * 100, 1)
                return {"available": True, "gpu_count": len(gpus), "gpus": gpus}
    except Exception:
        pass

    # 方案2: /host-proc（容器挂载了 /proc:/host-proc:ro）
    try:
        proc_gpu_dir = "/host-proc/driver/nvidia/gpus"
        if os.path.isdir(proc_gpu_dir):
            gpu_entries = os.listdir(proc_gpu_dir)
            if gpu_entries:
                gpus = []
                for pci_addr in sorted(gpu_entries):
                    info_file = os.path.join(proc_gpu_dir, pci_addr, "information")
                    if not os.path.isfile(info_file):
                        continue
                    gpu_info = {}
                    with open(info_file) as f:
                        for line in f:
                            if ":" in line:
                                key, _, val = line.partition(":")
                                gpu_info[key.strip()] = val.strip()
                    gpus.append({
                        "name": gpu_info.get("Model", "Unknown GPU"),
                        "gpu_util": 0,
                        "mem_used_mb": 0,
                        "mem_total_mb": 0,
                        "mem_percent": 0,
                        "temperature": 0,
                        "pci_addr": pci_addr,
                    })
                if gpus:
                    return {"available": True, "gpu_count": len(gpus), "gpus": gpus,
                            "source": "host-proc", "note": "nvidia-smi不可用，GPU信息来自宿主机/proc"}
    except Exception:
        pass

    return {"available": False, "gpu_count": 0, "gpus": []}



def _collect_docker():
    """采集 Docker 容器列表及 CPU/内存（纯 Python，无需 docker CLI）"""
    try:
        import http.client, json as _json

        def _docker_req(path, timeout=3):
            """通过 docker.sock 发送 HTTP 请求，返回解析后的 JSON"""
            conn = http.client.HTTPConnection("localhost")
            conn.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            conn.sock.settimeout(timeout)
            conn.sock.connect("/var/run/docker.sock")
            conn.request("GET", path)
            resp = conn.getresponse()
            body = resp.read()
            conn.close()
            return _json.loads(body) if resp.status == 200 else None

        containers = _docker_req("/containers/json?all=true") or []
        result = []
        for c in containers:
            name = c.get("Names", ["?"])[0].lstrip("/")
            state = c.get("State", "?")
            cpu_pct = 0.0
            mem_mb = 0.0
            mem_limit_mb = 0.0
            mem_pct = 0.0
            net_rx = 0.0
            net_tx = 0.0
            block_r = 0.0
            block_w = 0.0
            if state == "running":
                try:
                    stats = _docker_req(f"/containers/{c['Id']}/stats?stream=false", timeout=3)
                    if stats:
                        cpu_delta = stats.get("cpu_stats", {}).get("cpu_usage", {}).get("total_usage", 0) - \
                                    stats.get("precpu_stats", {}).get("cpu_usage", {}).get("total_usage", 0)
                        system_delta = stats.get("cpu_stats", {}).get("system_cpu_usage", 0) - \
                                       stats.get("precpu_stats", {}).get("system_cpu_usage", 1)
                        ncpus = len(stats.get("cpu_stats", {}).get("cpu_usage", {}).get("percpu_usage") or [1])
                        if system_delta > 0 and cpu_delta > 0:
                            cpu_pct = round(cpu_delta / system_delta * ncpus * 100, 1)
                        mem_usage = stats.get("memory_stats", {}).get("usage", 0)
                        mem_limit = stats.get("memory_stats", {}).get("limit", 1) or 1
                        mem_mb = round(mem_usage / (1024 * 1024), 1)
                        mem_limit_mb = round(mem_limit / (1024 * 1024), 1)
                        mem_pct = round(mem_usage / mem_limit * 100, 1) if mem_limit > 0 else 0
                        # Network
                        nets = stats.get("networks", {})
                        for iface in nets.values():
                            net_rx += iface.get("rx_bytes", 0)
                            net_tx += iface.get("tx_bytes", 0)
                        # Block I/O
                        blk = stats.get("blkio_stats", {}).get("io_service_bytes_recursive") or []
                        for b in blk:
                            if b.get("op") == "read":
                                block_r += b.get("value", 0)
                            elif b.get("op") == "write":
                                block_w += b.get("value", 0)
                except Exception:
                    pass
            result.append({
                "name": name, "status": state,
                "cpu": cpu_pct, "mem_mb": mem_mb, "mem_limit_mb": mem_limit_mb, "mem_pct": mem_pct,
                "net_rx": round(net_rx / (1024*1024), 1), "net_tx": round(net_tx / (1024*1024), 1),
                "block_r": round(block_r / (1024*1024), 1), "block_w": round(block_w / (1024*1024), 1),
            })
        return {"available": True, "containers": result}
    except Exception:
        return {"available": False, "containers": []}


def _collect_minio():
    """采集 MinIO 统计（每 5 分钟一次，太重了）"""
    try:
        from minio import Minio
        endpoint = os.getenv("MINIO_ENDPOINT", "minio:9000")
        access = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
        secret = os.getenv("MINIO_SECRET_KEY", "minioadmin")
        bucket = os.getenv("MINIO_BUCKET", "translator")
        client = Minio(endpoint, access_key=access, secret_key=secret, secure=False)
        if not client.bucket_exists(bucket):
            return {"available": True, "bucket": bucket, "object_count": 0, "total_size_mb": 0, "bucket_created": False}
        objects = list(client.list_objects(bucket, recursive=True))
        total_size = sum(o.size for o in objects) if objects else 0
        return {
            "available": True,
            "bucket": bucket,
            "object_count": len(objects),
            "total_size_mb": round(total_size / (1024 * 1024), 1),
        }
    except Exception:
        return {"available": False, "bucket": "?", "object_count": 0, "total_size_mb": 0}


def _collect_all():
    """执行分级缓存、并行采集，返回快照。"""
    now = time.time()
    collectors = {
        "system": _collect_system,
        "ollama": _collect_ollama,
        "redis": _collect_redis,
        "gpu": _collect_gpu,
        "docker": _collect_docker,
    }

    def get_component(name, fn):
        ttl = _CACHE_TTL[name]
        with _component_lock:
            cached = _component_cache.get(name)
            if cached and now - cached["ts"] < ttl:
                return cached["value"]
        try:
            value = fn()
        except Exception as exc:
            logger.debug(f"指标 {name} 采集失败: {exc}")
            with _component_lock:
                cached = _component_cache.get(name)
                if cached:
                    return cached["value"]
            defaults = {
                "system": {"cpu_percent": 0, "memory_percent": 0, "memory_used_mb": 0, "memory_total_mb": 0,
                            "disk_percent": 0, "disk_used_mb": 0, "disk_total_mb": 0, "net_rx_mb": 0,
                            "net_tx_mb": 0, "io_read_mb": 0, "io_write_mb": 0},
                "ollama": {"available": False, "model": "?", "parameter_size": "?"},
                "redis": {"available": False},
                "gpu": {"available": False, "gpu_count": 0, "gpus": []},
                "docker": {"available": False, "containers": []},
            }
            return defaults.get(name, {})
        with _component_lock:
            _component_cache[name] = {"ts": now, "value": value}
        return value

    # 首次采集和缓存失效时并行执行，避免 Docker/GPU/Ollama 互相阻塞。
    with ThreadPoolExecutor(max_workers=5, thread_name_prefix="metric") as pool:
        futures = {name: pool.submit(get_component, name, fn) for name, fn in collectors.items()}
        values = {name: futures[name].result() for name in collectors}
    sys_data = values["system"]
    ollama_data = values["ollama"]
    redis_data = values["redis"]
    gpu_data = values["gpu"]
    docker_data = values["docker"]

    from metrics import get_metrics as get_engine_metrics
    em = get_engine_metrics()

    # 请求统计（从 middleware 取）
    try:
        from app.metrics_middleware import get_request_stats
        req_stats = get_request_stats()
    except Exception:
        req_stats = {"total": 0, "errors": 0, "rpm": 0}

    snapshot = {
        "ts": now,
        "system": sys_data,
        "ollama": {
            **ollama_data,
            "avg_response_time": round(em.get("ollama", {}).get("avg_elapsed", 0), 2),
        },
        "redis": redis_data,
        "gpu": gpu_data,
        "docker": docker_data,
        "requests": req_stats,
    }

    # MinIO 每 5 分钟采集一次
    import time as _t
    if not hasattr(_collect_all, "_last_minio"):
        _collect_all._last_minio = 0
    if now - _collect_all._last_minio > 300:
        snapshot["minio"] = _collect_minio()
        _collect_all._last_minio = now

    # 保留上次的 MinIO 数据
    with _lock:
        if _snapshot and "minio" in _snapshot:
            snapshot["minio"] = _snapshot["minio"]

    return snapshot


def _collector_loop():
    """后台采集线程"""
    logger.info("指标采集器启动（5s 间隔）")
    while True:
        try:
            snap = _collect_all()
            with _lock:
                _snapshot.update(snap)
                _history.append({
                    "ts": snap["ts"],
                    "cpu": snap["system"]["cpu_percent"],
                    "mem_percent": snap["system"]["memory_percent"],
                    "mem_mb": snap["system"]["memory_used_mb"],
                    "disk": snap["system"]["disk_percent"],
                    "rpm": snap["requests"].get("rpm", 0),
                    "error_rate": snap["requests"].get("error_rate", 0),
                    "ollama_avg": snap["ollama"].get("avg_response_time", 0),
                    "redis_hit": snap["redis"].get("hit_rate", 0),
                    "redis_memory_mb": snap["redis"].get("used_memory_mb", 0),
                    "redis_clients": snap["redis"].get("connected_clients", 0),
                    "redis_ops": snap["redis"].get("ops_per_sec", 0),
                    "docker_containers": len(snap["docker"].get("containers", [])),
                    "gpu_util": snap["gpu"]["gpus"][0]["gpu_util"] if snap["gpu"].get("gpus") else 0,
                    "gpu_mem": snap["gpu"]["gpus"][0]["mem_used_mb"] if snap["gpu"].get("gpus") else 0,
                    "gpu_mem_percent": snap["gpu"]["gpus"][0].get("mem_percent", 0) if snap["gpu"].get("gpus") else 0,
                    "net_rx_rate_mbps": snap["system"].get("net_rx_rate_mbps", 0),
                    "net_tx_rate_mbps": snap["system"].get("net_tx_rate_mbps", 0),
                    "io_read_rate_mbps": snap["system"].get("io_read_rate_mbps", 0),
                    "io_write_rate_mbps": snap["system"].get("io_write_rate_mbps", 0),
                    "minio_objects": snap.get("minio", {}).get("object_count", 0),
                    "minio_size_mb": snap.get("minio", {}).get("total_size_mb", 0),
                })
                # 每容器独立历史（前端趋势图用）
                for c in snap["docker"].get("containers", []):
                    name = c.get("name", "?")
                    if name not in _CONTAINER_HISTORY:
                        _CONTAINER_HISTORY[name] = []
                    _CONTAINER_HISTORY[name].append({
                        "ts": snap["ts"],
                        "cpu": c.get("cpu", 0),
                        "mem_mb": c.get("mem_mb", 0),
                        "mem_pct": c.get("mem_pct", 0),
                        "net_rx": c.get("net_rx", 0),
                        "net_tx": c.get("net_tx", 0),
                        "block_r": c.get("block_r", 0),
                        "block_w": c.get("block_w", 0),
                    })
                    if len(_CONTAINER_HISTORY[name]) > _MAX_CT_HISTORY:
                        _CONTAINER_HISTORY[name] = _CONTAINER_HISTORY[name][-_MAX_CT_HISTORY:]
                if len(_history) > _MAX_HISTORY:
                    _history[:] = _history[-_MAX_HISTORY:]
            _save_history()
            # 同步写入 Prometheus gauges
            _update_prometheus(snap)
        except Exception as e:
            logger.warning(f"指标采集异常: {e}")
        time.sleep(5)


def _update_prometheus(snap: dict):
    """将采集的快照同步到 Prometheus 指标"""
    try:
        from app.prometheus_metrics import (
            ollama_available, ollama_avg_response,
            redis_available, redis_memory_mb, redis_hit_rate, redis_connected_clients,
            docker_containers_total, docker_containers_running,
            container_cpu, container_memory,
            container_net_rx, container_net_tx, container_block_r, container_block_w,
            gpu_available, gpu_utilization, gpu_memory_percent, gpu_temperature,
            tasks_pending, tasks_running, tasks_done, tasks_failed,
            system_net_rx_mb, system_net_tx_mb, system_io_read_mb, system_io_write_mb,
        )
        # Ollama
        ollama_available.set(1 if snap["ollama"].get("available") else 0)
        ollama_avg_response.set(snap["ollama"].get("avg_response_time", 0))
        # Redis
        redis_available.set(1 if snap["redis"].get("available") else 0)
        redis_memory_mb.set(snap["redis"].get("used_memory_mb", 0))
        redis_hit_rate.set(snap["redis"].get("hit_rate", 0))
        redis_connected_clients.set(snap["redis"].get("connected_clients", 0))
        # Docker
        ctrs = snap["docker"].get("containers", [])
        docker_containers_total.set(len(ctrs))
        docker_containers_running.set(sum(1 for c in ctrs if c.get("status") == "running"))
        for c in ctrs:
            name = c.get("name", "?")
            container_cpu.labels(container=name).set(c.get("cpu", 0))
            container_memory.labels(container=name).set(c.get("mem_mb", 0))
            container_net_rx.labels(container=name).set(c.get("net_rx", 0))
            container_net_tx.labels(container=name).set(c.get("net_tx", 0))
            container_block_r.labels(container=name).set(c.get("block_r", 0))
            container_block_w.labels(container=name).set(c.get("block_w", 0))
        # GPU
        gpus = snap["gpu"].get("gpus", [])
        gpu_available.set(1 if snap["gpu"].get("available") else 0)
        if gpus:
            gpu_utilization.set(gpus[0].get("gpu_util", 0))
            gpu_memory_percent.set(gpus[0].get("mem_percent", 0))
            gpu_temperature.set(gpus[0].get("temperature", 0))
        # Tasks（每 30s 查询一次数据库）
        _update_task_metrics()
        # 宿主机网络/IO（累计 MB）
        sys_data = snap.get("system", {})
        system_net_rx_mb.set(sys_data.get("net_rx_mb", 0))
        system_net_tx_mb.set(sys_data.get("net_tx_mb", 0))
        system_io_read_mb.set(sys_data.get("io_read_mb", 0))
        system_io_write_mb.set(sys_data.get("io_write_mb", 0))
    except Exception:
        pass


_last_task_metrics_time = 0


def _update_task_metrics():
    global _last_task_metrics_time
    now = time.time()
    if now - _last_task_metrics_time < 30:
        return
    _last_task_metrics_time = now
    try:
        from database import SessionLocal
        from models import Task
        from app.prometheus_metrics import tasks_pending, tasks_running, tasks_done, tasks_failed
        db = SessionLocal()
        tasks_pending.set(db.query(Task).filter(Task.status == "pending").count())
        tasks_running.set(db.query(Task).filter(Task.status == "running").count())
        tasks_done.set(db.query(Task).filter(Task.status == "done").count())
        tasks_failed.set(db.query(Task).filter(Task.status == "failed").count())
        db.close()
    except Exception:
        pass


def start_collector():
    """启动后台采集线程（由 main.py lifespan 调用）"""
    global _history, _collector_started
    if _collector_started:
        return None
    _collector_started = True
    _history = _load_history()
    t = threading.Thread(target=_collector_loop, daemon=True)
    t.start()
    return t


def get_snapshot():
    """获取最新快照（API 调用，O(1)）"""
    with _lock:
        return dict(_snapshot)


def get_history(minutes: int = 30):
    """获取历史数据（API 调用，O(1)）"""
    with _lock:
        if not _history:
            return []
        cutoff = time.time() - minutes * 60
        recent = [h for h in _history if h["ts"] >= cutoff]
        return recent


def get_container_history(name: str = None, minutes: int = 30):
    """获取容器级别历史数据"""
    with _lock:
        cutoff = time.time() - minutes * 60
        if name:
            ch = _CONTAINER_HISTORY.get(name, [])
            return [h for h in ch if h["ts"] >= cutoff]
        # 返回所有容器
        result = {}
        for cname, ch in _CONTAINER_HISTORY.items():
            recent = [h for h in ch if h["ts"] >= cutoff]
            if recent:
                result[cname] = recent
        return result