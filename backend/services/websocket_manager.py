# Organization: zhanggaoming
"""
WebSocket 连接管理 — Redis PubSub 跨进程推送

架构:
  Celery worker → Redis publish → 本模块 subscribe → WebSocket → browser
"""
import json
import threading
import asyncio
from fastapi import WebSocket
from typing import Dict, List
from loguru import logger
import time

# 单 task 最大连接数
MAX_CONNECTIONS_PER_TASK = 20
# Redis channel 前缀
PROGRESS_CHANNEL = "translator:progress"


class ConnectionManager:
    def __init__(self):
        self._lock = threading.Lock()
        self.active_connections: Dict[str, List[WebSocket]] = {}
        self.last_message: Dict[str, dict] = {}
        self._message_time: Dict[str, float] = {}
        self._last_cleanup: float = 0
        # Redis 订阅任务引用
        self._sub_tasks: Dict[str, asyncio.Task] = {}

    async def connect(self, websocket: WebSocket, task_id: str):
        await websocket.accept()

        with self._lock:
            if task_id not in self.active_connections:
                self.active_connections[task_id] = []

            if len(self.active_connections[task_id]) >= MAX_CONNECTIONS_PER_TASK:
                await websocket.close(code=4000, reason="连接数已达上限")
                return

            self.active_connections[task_id].append(websocket)

        # 发送最新缓存状态
        with self._lock:
            last = self.last_message.get(task_id)
        if last:
            try:
                await websocket.send_json(last)
            except Exception:
                pass

        # 启动 Redis 订阅（如果还没启动）
        await self._ensure_subscriber(task_id)

        logger.debug(f"WebSocket connected for task {task_id}")

    def disconnect(self, websocket: WebSocket, task_id: str):
        with self._lock:
            if task_id in self.active_connections:
                conns = self.active_connections[task_id]
                if websocket in conns:
                    conns.remove(websocket)
                if not conns:
                    del self.active_connections[task_id]

    async def _ensure_subscriber(self, task_id: str):
        """确保该 task_id 有 Redis 订阅在运行"""
        if task_id in self._sub_tasks:
            return
        loop = asyncio.get_event_loop()
        task = loop.create_task(self._subscribe_loop(task_id))
        self._sub_tasks[task_id] = task

    async def _subscribe_loop(self, task_id: str):
        """从 Redis 订阅进度消息，转发到所有 WebSocket 连接"""
        import os as _os
        pubsub = None
        channel = f"{PROGRESS_CHANNEL}:{task_id}"
        try:
            import redis.asyncio as aioredis
            host = _os.environ.get("REDIS_HOST", "redis")
            r = aioredis.Redis(host=host, port=6379, socket_connect_timeout=2,
                               socket_timeout=2, decode_responses=True)
            pubsub = r.pubsub()
            await pubsub.subscribe(channel)

            while True:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=30)
                if msg is None:
                    # 超时 — 检查是否还有连接
                    with self._lock:
                        if task_id not in self.active_connections:
                            break
                    continue

                data = json.loads(msg["data"])

                with self._lock:
                    self.last_message[task_id] = data
                    self._message_time[task_id] = time.time()
                    conns = list(self.active_connections.get(task_id, []))

                disconnected = []
                for ws in conns:
                    try:
                        await ws.send_json(data)
                    except Exception:
                        disconnected.append(ws)

                for ws in disconnected:
                    self.disconnect(ws, task_id)

        except Exception as e:
            logger.debug(f"Redis subscribe for {task_id} ended: {e}")
        finally:
            self._sub_tasks.pop(task_id, None)
            try:
                await pubsub.unsubscribe(channel)
                await pubsub.close()
            except Exception:
                pass

    def send_progress(self, task_id, progress, status,
                      result=None, error=None, detail=None, stage=None):
        """发布进度到 Redis（供 Celery worker 跨进程调用）"""
        import os as _os
        message = {
            "task_id": task_id,
            "progress": progress,
            "status": status,
            "result": result,
            "error": error,
            "detail": detail,
        }
        if stage:
            message["stage"] = stage
        try:
            import redis as _redis
            r = _redis.Redis(host=_os.environ.get("REDIS_HOST", "redis"), port=6379,
                             socket_connect_timeout=1, socket_timeout=1)
            r.publish(f"{PROGRESS_CHANNEL}:{task_id}", json.dumps(message))
        except Exception as e:
            logger.warning(f"Redis publish failed: {e}")


# 全局管理器实例
manager = ConnectionManager()
