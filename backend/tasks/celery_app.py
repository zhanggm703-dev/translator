# Organization: zhanggaoming
from celery import Celery
from celery.schedules import crontab
import os

from config import REDIS_URL
from app.logging_config import setup_logging

# API 与 worker 使用同一套 Loguru 文件格式，便于按 task_id/trace_id 联合排查。
setup_logging()

# =========================
# Celery 实例
# =========================
celery_app = Celery(
    "translator",
    broker=REDIS_URL,
    backend=REDIS_URL,
    include=["tasks.worker", "tasks.term_tasks"],
)

# =========================
# Celery 配置
# =========================
celery_app.conf.update(
    # 序列化
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",

    # 时区
    timezone="Asia/Shanghai",
    enable_utc=True,

    # 任务可靠性
    task_acks_late=True,
    task_reject_on_worker_lost=True,

    # 超时 — 文档翻译（Ollama 27B CPU 推理）可能耗时数小时，设 24h
    task_time_limit=86400,
    task_soft_time_limit=82800,

    # 结果过期 1 天
    result_expires=86400,

    # Worker — prefork 用于 CPU 密集型翻译任务
    worker_prefetch_multiplier=1,
    worker_max_tasks_per_child=50,
    worker_cancel_long_running_tasks_on_connection_loss=True,
    worker_concurrency=int(os.getenv("WORKER_CONCURRENCY", 2)),

    # 连接重试
    broker_connection_retry_on_startup=True,
    broker_connection_retry=True,
    broker_connection_max_retries=10,
    broker_connection_timeout=30,

    # Redis broker 传输配置
    # visibility_timeout: 未 ack 消息多久后被重新投递。
    # 设为 24h，与 task_time_limit 一致。超时后任务被重新投递，原 worker 被 SIGKILL。
    broker_transport_options={
        "visibility_timeout": 86400,
        "socket_keepalive": True,
    },

    # 任务路由 — 文档和文本分不同队列
    task_routes={
        'tasks.worker.translate_text_task':    {'queue': 'translation'},
        'tasks.worker.translate_document_task': {'queue': 'translation_doc'},
        'tasks.worker.cleanup_temp_files':      {'queue': 'maintenance'},
        'tasks.term_tasks.calibrate_terms_task': {'queue': 'maintenance'},
    },

    # 定时任务
    beat_schedule={
        "cleanup-temp-files": {
            "task": "tasks.worker.cleanup_temp_files",
            "schedule": crontab(hour=3, minute=0),
        },
        # 空闲期术语自动校准（每 6 小时；任务内再做 idle 门控，忙则跳过）
        "calibrate-terms": {
            "task": "tasks.term_tasks.calibrate_terms_task",
            "schedule": crontab(hour="*/6", minute=30),
        },
    },

    # 监控
    worker_send_task_events=True,
    task_send_sent_event=True,
)
