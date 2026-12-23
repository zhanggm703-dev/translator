# Organization: zhanggaoming
"""
Prometheus 指标导出 — 标准 OpenMetrics 格式

Gauge: 瞬时值 (CPU, 内存, 磁盘, GPU, 连接数)
Counter: 累计值 (请求总数, 翻译次数, 错误数)
Histogram: 分布 (请求延迟, 翻译耗时)
"""
from prometheus_client import Gauge, Counter, Histogram, generate_latest, REGISTRY
import psutil
import os
import time

# ── HTTP 请求指标 ──
http_requests_total = Counter(
    "translator_http_requests_total", "Total HTTP requests",
    ["method", "endpoint", "status"]
)
http_request_duration = Histogram(
    "translator_http_request_duration_seconds", "HTTP request duration",
    ["method", "endpoint"]
)

# ── 翻译指标 ──
translations_total = Counter(
    "translator_translations_total", "Total translations",
    ["type", "status", "engine"]
)
translation_duration = Histogram(
    "translator_translation_duration_seconds", "Translation duration",
    ["type", "engine"]
)

# ── 系统指标 ──
system_cpu_percent = Gauge("translator_system_cpu_percent", "CPU usage %")
system_memory_percent = Gauge("translator_system_memory_percent", "Memory usage %")
system_memory_bytes = Gauge("translator_system_memory_bytes", "Memory used bytes")
system_disk_percent = Gauge("translator_system_disk_percent", "Disk usage %")
system_net_rx_mb = Gauge("translator_system_net_rx_mb", "Host network RX MB")
system_net_tx_mb = Gauge("translator_system_net_tx_mb", "Host network TX MB")
system_io_read_mb = Gauge("translator_system_io_read_mb", "Host disk read MB")
system_io_write_mb = Gauge("translator_system_io_write_mb", "Host disk write MB")
system_net_rx_rate_mbps = Gauge("translator_system_net_rx_rate_mbps", "Host network RX rate MB/s")
system_net_tx_rate_mbps = Gauge("translator_system_net_tx_rate_mbps", "Host network TX rate MB/s")
system_io_read_rate_mbps = Gauge("translator_system_io_read_rate_mbps", "Host disk read rate MB/s")
system_io_write_rate_mbps = Gauge("translator_system_io_write_rate_mbps", "Host disk write rate MB/s")

# ── 翻译引擎指标 ──
ollama_available = Gauge("translator_ollama_available", "Ollama available (1=yes)")
ollama_avg_response = Gauge("translator_ollama_avg_response_seconds", "Ollama avg response time")

# ── Redis 指标 ──
redis_available = Gauge("translator_redis_available", "Redis available (1=yes)")
redis_memory_mb = Gauge("translator_redis_memory_mb", "Redis used memory MB")
redis_hit_rate = Gauge("translator_redis_hit_rate", "Redis cache hit rate %")
redis_connected_clients = Gauge("translator_redis_connected_clients", "Redis connected clients")

# ── Docker 指标 ──
docker_containers_total = Gauge("translator_docker_containers_total", "Total Docker containers")
docker_containers_running = Gauge("translator_docker_containers_running", "Running Docker containers")
container_cpu = Gauge("translator_container_cpu_percent", "Container CPU %", ["container"])
container_memory = Gauge("translator_container_memory_mb", "Container memory MB", ["container"])
container_net_rx = Gauge("translator_container_net_rx_mb", "Container network RX MB", ["container"])
container_net_tx = Gauge("translator_container_net_tx_mb", "Container network TX MB", ["container"])
container_block_r = Gauge("translator_container_block_r_mb", "Container block read MB", ["container"])
container_block_w = Gauge("translator_container_block_w_mb", "Container block write MB", ["container"])

# ── GPU 指标 ──
gpu_available = Gauge("translator_gpu_available", "GPU available (1=yes)")
gpu_utilization = Gauge("translator_gpu_utilization_percent", "GPU utilization %")
gpu_memory_percent = Gauge("translator_gpu_memory_percent", "GPU memory %")
gpu_temperature = Gauge("translator_gpu_temperature_celsius", "GPU temperature C")

# ── 任务指标 ──
tasks_pending = Gauge("translator_tasks_pending", "Pending tasks")
tasks_running = Gauge("translator_tasks_running", "Running tasks")
tasks_done = Gauge("translator_tasks_done_total", "Completed tasks")
tasks_failed = Gauge("translator_tasks_failed_total", "Failed tasks")

# ── 记忆库指标 ──
memory_queries_total = Counter("translator_memory_queries_total", "Memory queries")
memory_hits_total = Counter("translator_memory_hits_total", "Memory hits")


def collect_metrics():
    """采集当前系统指标并更新 Prometheus gauges。
    由 /metrics 端点调用（每次 scrape 采集一次）。
    轻量级——不调用 Docker socket 或 nvidia-smi，只做 psutil。
    重量级指标由后台 collector 更新。
    """
    try:
        # 优先复用后台采集器快照，避免 Prometheus scrape 再次读取系统和磁盘。
        from app.metrics_collector import get_snapshot
        snap = get_snapshot()
        system = snap.get("system", {})
        if system:
            system_cpu_percent.set(system.get("cpu_percent", 0))
            system_memory_percent.set(system.get("memory_percent", 0))
            system_memory_bytes.set(system.get("memory_used_mb", 0) * 1024 * 1024)
            system_disk_percent.set(system.get("disk_percent", 0))
        else:
            system_cpu_percent.set(psutil.cpu_percent(interval=0))
            mem = psutil.virtual_memory()
            system_memory_percent.set(mem.percent)
            system_memory_bytes.set(mem.used)
            system_disk_percent.set(psutil.disk_usage("/").percent)
        if system:
            system_net_rx_mb.set(system.get("net_rx_mb", 0))
            system_net_tx_mb.set(system.get("net_tx_mb", 0))
            system_io_read_mb.set(system.get("io_read_mb", 0))
            system_io_write_mb.set(system.get("io_write_mb", 0))
            system_net_rx_rate_mbps.set(system.get("net_rx_rate_mbps", 0))
            system_net_tx_rate_mbps.set(system.get("net_tx_rate_mbps", 0))
            system_io_read_rate_mbps.set(system.get("io_read_rate_mbps", 0))
            system_io_write_rate_mbps.set(system.get("io_write_rate_mbps", 0))
        else:
            io = psutil.disk_io_counters()
            if io:
                system_io_read_mb.set(round(io.read_bytes / (1024**2), 1))
                system_io_write_mb.set(round(io.write_bytes / (1024**2), 1))
    except Exception:
        pass


def metrics_endpoint():
    """生成 Prometheus 格式的指标响应"""
    collect_metrics()
    return generate_latest(REGISTRY)