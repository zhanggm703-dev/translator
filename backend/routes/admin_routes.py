# Organization: zhanggaoming
"""
管理员路由 — 用户管理 / 引擎切换 / 统计 / 指标 / 操作日志 / 并发控制
"""
import os
from datetime import datetime as _dt_alias
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session
from sqlalchemy import func
from pydantic import BaseModel, Field
from typing import Optional
from loguru import logger

from auth import get_db, require_admin
from models import User, Task
from config import TRANSLATE_ENGINE, ENGINE_CONFIG_FILE

router = APIRouter(prefix="/api/admin", tags=["admin"])

# =========================
# 操作日志持久化（SQLite，容器重启不丢失）
# =========================
import threading
from datetime import datetime as dt

def _add_log(action: str, username: str, detail: str = "", status: str = "success"):
    """写入操作日志到 audit_logs 表（status: success | error）"""
    from database import SessionLocal
    from models import AuditLog
    db = SessionLocal()
    try:
        entry = AuditLog(
            action=action,
            username=username,
            detail=detail,
            status=status,
        )
        db.add(entry)
        db.commit()

        # 每次写入后轻量清理：保留最近 10000 条
        total = db.query(AuditLog).count()
        if total > 10500:
            cutoff_id = db.query(AuditLog.id).order_by(AuditLog.id.desc())\
                .offset(10000).limit(1).scalar()
            if cutoff_id:
                db.query(AuditLog).filter(AuditLog.id <= cutoff_id).delete()
                db.commit()
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
    finally:
        db.close()


# =========================
# Schemas
# =========================
class UserCreate(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(default="", min_length=6, max_length=128)
    role: str = Field(default="user")
    email: str = Field(default="")


class UserUpdate(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    role: Optional[str] = None
    is_active: Optional[bool] = None
    email: Optional[str] = None


class UserResponse(BaseModel):
    id: int
    username: str
    role: str
    is_active: bool
    created_at: Optional[_dt_alias] = None
    last_login: Optional[_dt_alias] = None
    last_login_ip: Optional[str] = None

    class Config:
        from_attributes = True


class EngineSwitchRequest(BaseModel):
    engine: str = Field(..., pattern="^(ollama|vllm)$")
    ollama_model: Optional[str] = None
    vllm_model: Optional[str] = None


# =========================
# 用户管理（分页）
# =========================
@router.get("/users")
def list_users(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
    skip: int = Query(default=0),
    limit: int = Query(default=10, le=200),
    search: Optional[str] = Query(default=None),
    role: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
):
    query = db.query(User)
    if search:
        query = query.filter(User.username.contains(search))
    if role:
        query = query.filter(User.role == role)
    if status:
        is_active = status == "active"
        query = query.filter(User.is_active == is_active)

    total = query.count()
    items = query.order_by(User.id).offset(skip).limit(limit).all()

    # 前端期望 email 字段
    result = []
    for u in items:
        result.append({
            "id": u.id,
            "username": u.username,
            "email": "",
            "role": u.role,
            "status": "active" if u.is_active else "disabled",
            "created_at": u.created_at.isoformat() if u.created_at else None,
            "last_login": u.last_login.isoformat() if u.last_login else None,
            "last_login_ip": u.last_login_ip,
        })

    return {"items": result, "total": total}


@router.post("/users")
def create_user(
    req: UserCreate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    existing = db.query(User).filter(User.username == req.username).first()
    if existing:
        raise HTTPException(409, f"用户名 '{req.username}' 已存在")

    from auth import hash_password
    user = User(
        username=req.username,
        password_hash=hash_password(req.password),
        role=req.role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    logger.info(f"管理员创建用户: {user.username} (role={user.role})")
    _add_log("create_user", _admin.username, f"创建用户 {user.username}")
    return {
        "id": user.id,
        "username": user.username,
        "email": "",
        "role": user.role,
        "status": "active",
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


@router.put("/users/{user_id}")
def update_user(
    user_id: int,
    req: UserUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "用户不存在")

    if req.username is not None:
        existing = db.query(User).filter(User.username == req.username, User.id != user_id).first()
        if existing:
            raise HTTPException(409, f"用户名 '{req.username}' 已被占用")
        user.username = req.username
    if req.password is not None and req.password:
        from auth import hash_password
        user.password_hash = hash_password(req.password)
    if req.role is not None:
        user.role = req.role
    if req.is_active is not None:
        user.is_active = req.is_active

    db.commit()
    db.refresh(user)
    logger.info(f"管理员更新用户: {user.username}")
    _add_log("update_user", _admin.username, f"修改用户 {user.username}")
    return {
        "id": user.id,
        "username": user.username,
        "email": "",
        "role": user.role,
        "status": "active" if user.is_active else "disabled",
    }


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "用户不存在")
    if user_id == admin.id:
        raise HTTPException(400, "不能删除自己")
    db.delete(user)
    db.commit()
    logger.info(f"管理员删除用户: {user.username}")
    _add_log("delete_user", admin.username, f"删除用户 {user.username}")
    return {"message": "已删除"}


# =========================
# 管理员重置用户密码
# =========================
class PasswordResetRequest(BaseModel):
    password: str = Field(..., min_length=6, max_length=128)

@router.put("/users/{user_id}/password")
def admin_reset_password(
    user_id: int,
    req: PasswordResetRequest,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    from auth import hash_password
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "用户不存在")
    user.password_hash = hash_password(req.password)
    db.commit()
    logger.info(f"管理员重置用户 {user.username} 密码")
    _add_log("reset_password", _admin.username, f"重置用户 {user.username} 密码")
    return {"message": "密码已重置"}


# =========================
# 用户状态切换
# =========================
class StatusToggleRequest(BaseModel):
    status: str = Field(default="active")  # "active" | "disabled"

@router.put("/users/{user_id}/status")
def toggle_user_status(
    user_id: int,
    req: StatusToggleRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(404, "用户不存在")
    if user_id == admin.id:
        raise HTTPException(400, "不能禁用自己的账户")
    user.is_active = req.status == "active"
    db.commit()
    action = "启用" if user.is_active else "禁用"
    logger.info(f"管理员{action}用户: {user.username}")
    _add_log(f"{'enable' if user.is_active else 'disable'}_user", admin.username, f"{action}用户 {user.username}")
    return {"message": f"用户已{action}", "is_active": user.is_active}


# =========================
# 引擎配置读取
# =========================
@router.get("/engine")
def get_engine_config(_admin: User = Depends(require_admin)):
    """获取当前引擎配置（运行环境 + 配置文件双重读取）"""
    ollama_model = os.getenv("MODEL", os.getenv("OLLAMA_MODEL", "translategemma:27b"))
    vllm_model = os.getenv("VLLM_MODEL", "")
    engine = os.getenv("TRANSLATE_ENGINE", "ollama")

    # 同时读配置文件，用于对比 runtime env vs 文件
    file_config = {}
    try:
        if os.path.exists(ENGINE_CONFIG_FILE):
            with open(ENGINE_CONFIG_FILE) as f:
                for line in f:
                    line = line.strip()
                    if "=" in line:
                        k, v = line.split("=", 1)
                        file_config[k] = v
    except Exception:
        pass

    # 当前进程实际使用的模型
    active_model = ollama_model if engine == "ollama" else vllm_model

    return {
        "engine": engine,
        "ollama_model": ollama_model,
        "vllm_model": vllm_model,
        "active_model": active_model,
        "vllm_url": os.getenv("VLLM_URL", "http://vllm:8000/v1/chat/completions"),
        "file_config": file_config,           # 配置文件内容
        "synced": file_config.get("TRANSLATE_ENGINE", "") == engine
                  and (engine != "ollama" or file_config.get("MODEL", "") == ollama_model)
                  and (engine != "vllm" or file_config.get("VLLM_MODEL", "") == vllm_model),
    }


# =========================
# 引擎配置保存
# =========================
@router.put("/engine")
def update_engine_config(
    req: EngineSwitchRequest,
    _admin: User = Depends(require_admin),
):
    """更新引擎配置 (前端直接调用)"""
    config_lines = [f"TRANSLATE_ENGINE={req.engine}"]
    if req.engine == "ollama" and req.ollama_model:
        config_lines.append(f"MODEL={req.ollama_model}")
    if req.engine == "vllm" and req.vllm_model:
        config_lines.append(f"VLLM_MODEL={req.vllm_model}")

    conf_dir = os.path.dirname(ENGINE_CONFIG_FILE) or "."
    os.makedirs(conf_dir, exist_ok=True)
    with open(ENGINE_CONFIG_FILE, "w") as f:
        f.write("\n".join(config_lines) + "\n")

    os.environ["TRANSLATE_ENGINE"] = req.engine
    if req.engine == "ollama" and req.ollama_model:
        os.environ["MODEL"] = req.ollama_model
    if req.engine == "vllm" and req.vllm_model:
        os.environ["VLLM_MODEL"] = req.vllm_model

    model = req.ollama_model if req.engine == "ollama" else req.vllm_model
    logger.info(f"翻译引擎已切换: {req.engine} / {model or '默认'}")
    _add_log("switch_engine", _admin.username, f"切换引擎到 {req.engine} / {model or '默认'}")
    return {
        "message": f"引擎已切换为 {req.engine}",
        "config": {
            "engine": req.engine,
            "ollama_model": req.ollama_model or os.getenv("MODEL", ""),
            "vllm_model": req.vllm_model or os.getenv("VLLM_MODEL", ""),
        }
    }

# =========================
# 引擎切换 (兼容旧接口)
# =========================
@router.post("/engine/switch")
def switch_engine(
    req: EngineSwitchRequest,
    _admin: User = Depends(require_admin),
):
    config_lines = [f"TRANSLATE_ENGINE={req.engine}"]
    if req.engine == "ollama" and req.ollama_model:
        config_lines.append(f"MODEL={req.ollama_model}")
    if req.engine == "vllm" and req.vllm_model:
        config_lines.append(f"VLLM_MODEL={req.vllm_model}")

    conf_dir = os.path.dirname(ENGINE_CONFIG_FILE) or "."
    os.makedirs(conf_dir, exist_ok=True)
    with open(ENGINE_CONFIG_FILE, "w") as f:
        f.write("\n".join(config_lines) + "\n")

    os.environ["TRANSLATE_ENGINE"] = req.engine
    if req.engine == "ollama" and req.ollama_model:
        os.environ["MODEL"] = req.ollama_model
    if req.engine == "vllm" and req.vllm_model:
        os.environ["VLLM_MODEL"] = req.vllm_model

    model = req.ollama_model if req.engine == "ollama" else req.vllm_model
    logger.info(f"翻译引擎已切换: {req.engine} / {model or '默认'}")
    _add_log("switch_engine", _admin.username, f"切换引擎到 {req.engine} / {model or '默认'}")
    return {"message": f"引擎已切换为 {req.engine}", "engine": req.engine}


# =========================
# 统计
# =========================
@router.get("/stats")
def get_stats(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    total_users = db.query(func.count(User.id)).scalar()
    total_tasks = db.query(func.count(Task.id)).scalar()
    done_tasks = db.query(func.count(Task.id)).filter(Task.status == "done").scalar()
    failed_tasks = db.query(func.count(Task.id)).filter(Task.status == "failed").scalar()

    return {
        "users": total_users,
        "tasks": {
            "total": total_tasks,
            "done": done_tasks,
            "failed": failed_tasks,
        },
        "engine": os.getenv("TRANSLATE_ENGINE", "ollama"),
    }


# =========================
# 每日统计（近7天翻译量）
# =========================
@router.get("/stats/daily")
def get_daily_stats(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """近 7 天每天的任务创建数/完成数/失败数"""
    from datetime import datetime as _dt, timedelta as _td
    today = _dt.utcnow().date()
    results = []
    for i in range(6, -1, -1):
        day = today - _td(days=i)
        day_start = _dt(day.year, day.month, day.day)
        day_end = day_start + _td(days=1)
        total = db.query(func.count(Task.id)).filter(
            Task.created_at >= day_start, Task.created_at < day_end
        ).scalar() or 0
        done = db.query(func.count(Task.id)).filter(
            Task.created_at >= day_start, Task.created_at < day_end,
            Task.status == "done"
        ).scalar() or 0
        failed = db.query(func.count(Task.id)).filter(
            Task.created_at >= day_start, Task.created_at < day_end,
            Task.status == "failed"
        ).scalar() or 0
        results.append({
            "date": day.strftime("%m-%d"),
            "total": total,
            "done": done,
            "failed": failed,
        })
    return results


# =========================
# 记忆库命中率统计
# =========================
@router.get("/stats/memory")
def get_memory_stats(_admin: User = Depends(require_admin)):
    """记忆库查询次数 / 命中次数 / 命中率"""
    try:
        import redis as _redis
        r = _redis.Redis(host=os.environ.get("REDIS_HOST", "redis"), port=6379,
                         socket_connect_timeout=2, socket_timeout=2, decode_responses=True)
        queries = int(r.get("translator:memory:queries:total") or 0)
        hits = int(r.get("translator:memory:hits:total") or 0)
        hit_rate = round(hits / max(queries, 1) * 100, 1)
        return {"queries": queries, "hits": hits, "hit_rate": hit_rate}
    except Exception:
        return {"queries": 0, "hits": 0, "hit_rate": 0.0}


# =========================
# 操作日志（分页）
# =========================
@router.get("/logs")
def get_logs(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
    skip: int = Query(default=0),
    limit: int = Query(default=50, le=200),
    username: Optional[str] = Query(default=None),
    action: Optional[str] = Query(default=None),
):
    from models import AuditLog
    query = db.query(AuditLog)
    if username:
        query = query.filter(AuditLog.username == username)
    if action:
        query = query.filter(AuditLog.action == action)
    total = query.count()
    items = query.order_by(AuditLog.created_at.desc()).offset(skip).limit(limit).all()

    return {
        "items": [
            {
                "id": item.id,
                "action": item.action,
                "username": item.username,
                "detail": item.detail,
                "status": item.status,
                "created_at": item.created_at.isoformat() if item.created_at else "",
            }
            for item in items
        ],
        "total": total,
    }


# =========================
# 实时指标
# =========================

def _check_ollama():
    """检查 Ollama 是否可用并获取模型信息"""
    import requests as _req
    ollama_url = os.getenv("OLLAMA_URL", "http://ollama:11434/api/chat")
    base = ollama_url.rsplit("/api/", 1)[0]
    try:
        r = _req.get(f"{base}/api/tags", timeout=3)
        if r.status_code == 200:
            models = r.json().get("models", [])
            if models:
                m = models[0]
                return {
                    "available": True,
                    "model": m.get("name", "?"),
                    "parameter_size": m.get("details", {}).get("parameter_size", "?"),
                }
        # 有响应但不是200 — 尝试 /api/version
        r2 = _req.get(f"{base}/api/version", timeout=2)
        if r2.status_code == 200:
            return {"available": True, "model": "?", "parameter_size": "?"}
    except Exception:
        pass
    return {"available": False, "model": "?", "parameter_size": "?"}


_redis_cache = None
_redis_cache_time = 0


def _check_redis():
    """检查 Redis 并获取 INFO（15秒缓存）"""
    global _redis_cache, _redis_cache_time
    import time as _t2
    now = _t2.time()
    import time as _t
    if _redis_cache is not None and (_t.time() - _redis_cache_time) < 15:
        return _redis_cache
    import redis as _redis
    try:
        import os as _os2
        r = _redis.Redis(host=_os2.environ.get("REDIS_HOST", "redis"), port=6379, socket_connect_timeout=2, socket_timeout=2, decode_responses=True)
        r.ping()
        info = r.info()  # redis-py 5.x 返回扁平 dict，所有 key 在顶层
        # 计算命中率
        hits = info.get("keyspace_hits", 0)
        misses = info.get("keyspace_misses", 0)
        total_ops = hits + misses
        hit_rate = round(hits / max(total_ops, 1) * 100, 1)
        # 计算碎片率
        used = info.get("used_memory_rss", 0)
        alloc = info.get("used_memory", 1)
        frag_ratio = round(used / max(alloc, 1), 2)
        result = {
            "available": True,
            "version": info.get("redis_version", "?"),
            "uptime_days": round(int(info.get("uptime_in_seconds", 0)) / 86400, 1),
            "used_memory_mb": round(int(info.get("used_memory", 0)) / (1024 * 1024), 1),
            "used_memory_peak_mb": round(int(info.get("used_memory_peak", 0)) / (1024 * 1024), 1),
            "hit_rate": hit_rate,
            "connected_clients": info.get("connected_clients", 0),
            "total_connections": info.get("total_connections_received", 0),
            "total_commands": info.get("total_commands_processed", 0),
            "fragmentation_ratio": frag_ratio,
            "ops_per_sec": info.get("instantaneous_ops_per_sec", 0),
            "blocked_clients": info.get("blocked_clients", 0),
            "expired_keys": info.get("expired_keys", 0),
            "evicted_keys": info.get("evicted_keys", 0),
        }
        _redis_cache = result
        _redis_cache_time = _t.time()
        return result
    except Exception:
        return {"available": False, "version": "?", "used_memory_mb": 0, "uptime_days": 0,
                "used_memory_peak_mb": 0, "hit_rate": 0, "connected_clients": 0,
                "total_connections": 0, "total_commands": 0, "fragmentation_ratio": 0,
                "ops_per_sec": 0, "blocked_clients": 0, "expired_keys": 0, "evicted_keys": 0}


def _check_minio():
    """检查 MinIO 连接并统计对象"""
    try:
        from minio import Minio as _Minio
        endpoint = os.getenv("MINIO_ENDPOINT", "minio:9000")
        access = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
        secret = os.getenv("MINIO_SECRET_KEY", "minioadmin")
        bucket = os.getenv("MINIO_BUCKET", "translator")
        client = _Minio(endpoint, access_key=access, secret_key=secret, secure=False)
        bucket_exists = client.bucket_exists(bucket)
        if not bucket_exists:
            client.make_bucket(bucket)
        objects = list(client.list_objects(bucket, recursive=True))
        total_size = sum(o.size for o in objects) if objects else 0
        return {
            "available": True,
            "bucket_exists": True,
            "bucket": bucket,
            "object_count": len(objects),
            "total_size_mb": round(total_size / (1024 * 1024), 1),
        }
    except Exception:
        return {"available": False, "bucket": "?", "object_count": 0, "total_size_mb": 0}


def _check_docker():
    """通过 docker.sock 查询容器列表"""
    import json as _json, socket as _sock
    try:
        sock = _sock.socket(_sock.AF_UNIX, _sock.SOCK_STREAM)
        sock.settimeout(3)
        sock.connect("/var/run/docker.sock")
        request = "GET /containers/json?all=true HTTP/1.0\r\nHost: localhost\r\n\r\n"
        sock.sendall(request.encode())
        response = b""
        while True:
            try:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                response += chunk
            except _sock.timeout:
                break
        sock.close()
        _, body = response.split(b"\r\n\r\n", 1)
        containers = _json.loads(body)
        return {
            "available": True,
            "containers": [
                {"name": c.get("Names", ["?"])[0].lstrip("/"), "status": c.get("State", "?")}
                for c in containers
            ],
        }
    except Exception:
        return {"available": False, "containers": []}


def _check_gpu():
    """检查 GPU（优先 nvidia-smi，兜底 docker）"""
    import subprocess as _sp
    try:
        out = _sp.run(["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
                        "--format=csv,noheader,nounits"],
                       capture_output=True, text=True, timeout=5)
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
                        "mem_percent": round(int(parts[2])/max(int(parts[3]),1)*100, 1) if parts[2].isdigit() and parts[3].isdigit() else 0,
                        "temperature": int(parts[4]) if parts[4].isdigit() else 0,
                    })
            if gpus:
                return {"available": True, "gpu_count": len(gpus), "gpus": gpus}
    except Exception:
        pass
    return {"available": False, "gpu_count": 0, "gpus": []}


# =========================
# 统一仪表盘接口（一次请求返回全部）
# =========================
@router.get("/dashboard")
def get_dashboard(minutes: int = Query(default=30, le=1440),
                  _admin: User = Depends(require_admin)):
    """一次请求返回实时 + 历史数据，替代前端多接口并发轮询"""
    from app.metrics_collector import get_snapshot, get_history
    snap = get_snapshot()
    hist = get_history(minutes)

    return {
        "realtime": snap,
        "history": {
            "cpu": [h["cpu"] for h in hist],
            "mem_percent": [h["mem_percent"] for h in hist],
            "disk": [h["disk"] for h in hist],
            "rpm": [h["rpm"] for h in hist],
            "ollama_avg": [h["ollama_avg"] for h in hist],
            "redis_hit": [h["redis_hit"] for h in hist],
            "docker_count": [h["docker_containers"] for h in hist],
            "gpu_util": [h["gpu_util"] for h in hist],
            "ts": [h["ts"] for h in hist],
        },
    }


@router.get("/metrics/containers")
def get_container_metrics(minutes: int = Query(default=30, le=1440),
                          _admin: User = Depends(require_admin)):
    from app.metrics_collector import get_container_history, get_snapshot
    history = get_container_history(minutes=minutes)
    realtime = get_snapshot()
    return {
        "containers": realtime.get("docker", {}).get("containers", []),
        "history": history,
    }


@router.get("/metrics")
def get_metrics(_admin: User = Depends(require_admin)):
    global _metrics_cache, _metrics_cache_time
    import time as _t
    if _metrics_cache is not None and (_t.time() - _metrics_cache_time) < 10:
        return _metrics_cache
    import psutil
    from metrics import get_metrics as get_engine_metrics
    from app.metrics_middleware import get_request_stats

    cpu = psutil.cpu_percent(interval=0)
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")

    em = get_engine_metrics()

    result = {
        "system": {
            "cpu_percent": cpu,
            "memory": {
                "percent": mem.percent,
                "used_mb": round(mem.used / (1024**2), 1),
                "total_mb": round(mem.total / (1024**2), 1),
            },
            "disk": {
                "percent": disk.percent,
                "used_mb": round(disk.used / (1024**2), 1),
                "total_mb": round(disk.total / (1024**2), 1),
            },
        },
        "ollama": {
            **_check_ollama(),
            "avg_response_time": round(em.get("ollama", {}).get("avg_elapsed", 0), 2),
        },
        "redis": _check_redis(),
        "minio": _check_minio(),
        "gpu": _check_gpu(),
        "docker": _check_docker(),
        "requests": get_request_stats(),
    }
    _metrics_cache = result
    _metrics_cache_time = _t.time()
    return result


# ── 指标缓存（10秒，减轻 Ollama/MinIO/Docker 检测压力）──
_metrics_cache = None
_metrics_cache_time = 0


# =========================
# 历史指标 (真实快照)
# =========================
@router.get("/metrics/history")
def get_metrics_history(
    metric_type: str = Query(default="system"),
    minutes: int = Query(default=30, le=10080),
    hours: int = Query(default=0, le=720),
    _admin: User = Depends(require_admin),
):
    # 兼容前端传 hours 参数
    if hours > 0:
        minutes = hours * 60

    # system / docker 从采集器取高频数据，其他类型走旧路径
    if metric_type == "system":
        from app.metrics_collector import get_history as collector_history
        hist = collector_history(minutes)
        return {
            "data": [
                {"time": int(h["ts"] * 1000), "cpu": h["cpu"], "memory": h["mem_percent"], "disk": h["disk"]}
                for h in hist
            ]
        }
    if metric_type == "docker":
        from app.metrics_collector import get_container_history, get_snapshot
        history = get_container_history(minutes=minutes)
        realtime = get_snapshot()
        return {
            "containers": realtime.get("docker", {}).get("containers", []),
            "history": history,
        }

    from app.metrics_middleware import get_history as mw_history
    return mw_history(metric_type, minutes)


# =========================
# 文档翻译并发控制 (Redis + 文件双写持久化)
# =========================
import os as _os
import json as _json
from pathlib import Path as _Path

_DOC_CONCURRENCY_FILE = str(_Path(__file__).resolve().parent.parent / ".doc_concurrency")
_DOC_CONCURRENCY_KEY = "translator:doc_concurrency:limit"
_DOC_ACTIVE_KEY = "translator:doc_concurrency:active"
_DEFAULT_CONCURRENCY = 2


def _redis_client():
    import redis as _redis
    return _redis.Redis(host=os.environ.get("REDIS_HOST", "redis"), port=6379,
                        socket_connect_timeout=2, socket_timeout=2, decode_responses=True)


def _read_concurrency_limit() -> int:
    """Redis → 文件 → 默认值 三级降级读取"""
    try:
        r = _redis_client()
        val = r.get(_DOC_CONCURRENCY_KEY)
        if val is not None:
            return int(val)
    except Exception:
        pass
    try:
        if _os.path.exists(_DOC_CONCURRENCY_FILE):
            with open(_DOC_CONCURRENCY_FILE) as f:
                return int(f.read().strip())
    except Exception:
        pass
    return _DEFAULT_CONCURRENCY


def _write_concurrency_limit(limit: int):
    """Redis + 文件双写"""
    try:
        _os.makedirs(_os.path.dirname(_DOC_CONCURRENCY_FILE), exist_ok=True)
        with open(_DOC_CONCURRENCY_FILE, "w") as f:
            f.write(str(limit))
    except Exception as e:
        logger.warning(f"并发配置文件写入失败: {e}")
    try:
        r = _redis_client()
        r.set(_DOC_CONCURRENCY_KEY, str(limit))
    except Exception as e:
        logger.warning(f"并发配置 Redis 写入失败: {e}")


def get_concurrency_active() -> int:
    """从 DB 实时计算活跃文档任务数（权威来源，避免 Redis 计数器泄漏导致假满）。"""
    try:
        from database import SessionLocal
        from models import Task as TaskModel
        db = SessionLocal()
        try:
            return db.query(TaskModel).filter(
                TaskModel.type == "document",
                TaskModel.status.in_(("pending", "queued", "running", "paused")),
            ).count()
        finally:
            db.close()
    except Exception:
        return 0


def incr_concurrency_active() -> int:
    """返回"当前活跃数+1"（预估新增任务后的值）。以 DB 为准，不写 Redis 计数器。"""
    return get_concurrency_active() + 1


def decr_concurrency_active():
    """以 DB 为准，任务状态变化自动反映，无需递减。保留空实现兼容旧调用。"""
    return None


@router.get("/doc-concurrency")
def get_doc_concurrency(_admin: User = Depends(require_admin)):
    return {"limit": _read_concurrency_limit(), "active_count": get_concurrency_active()}


class ConcurrencyUpdate(BaseModel):
    limit: int = Field(..., ge=1, le=10)


@router.put("/doc-concurrency")
def set_doc_concurrency(
    req: ConcurrencyUpdate,
    _admin: User = Depends(require_admin),
):
    _write_concurrency_limit(req.limit)
    logger.info(f"文档并发数已更新: {req.limit}")
    _add_log("update_concurrency", _admin.username, f"设置并发数为 {req.limit}")
    return {"limit": req.limit, "active_count": get_concurrency_active(), "message": "已更新"}


@router.get("/doc-concurrency/tasks")
def list_active_doc_tasks(
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """列出正在进行的文档翻译任务，供管理员查看并强制删除。"""
    active_status = ("pending", "queued", "running", "paused")
    tasks = (
        db.query(Task)
        .filter(Task.type == "document", Task.status.in_(active_status))
        .order_by(Task.created_at.desc())
        .all()
    )
    items = []
    for t in tasks:
        username = "匿名"
        if t.user_id is not None:
            u = db.query(User).filter(User.id == t.user_id).first()
            if u:
                username = u.username
        items.append({
            "task_id": t.id,
            "username": username,
            "filename": t.filename or "",
            "status": t.status,
            "progress": round(float(t.progress or 0), 1),
            "created_at": t.created_at.isoformat() if t.created_at else "",
        })
    return {
        "items": items,
        "total": len(items),
        "limit": _read_concurrency_limit(),
        "active_count": get_concurrency_active(),
    }


@router.delete("/doc-concurrency/tasks/{task_id}")
def force_delete_doc_task(
    task_id: str,
    _admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """管理员强制删除/取消正在进行的文档翻译任务。

    跨进程机制：把 DB 状态改为 cancelled，worker 的暂停监控线程每 3 秒轮询检测，
    会中断卡在 Ollama 流式请求中的任务，随后 worker 自身的取消检查会退出并清理。
    """
    task = db.query(Task).filter(Task.id == task_id, Task.type == "document").first()
    if not task:
        raise HTTPException(404, "任务不存在")
    if task.status in ("done", "failed", "cancelled"):
        raise HTTPException(400, f"任务已结束（状态：{task.status}），无需删除")

    old_status = task.status
    task.status = "cancelled"
    task.error = f"管理员 {_admin.username} 强制删除"
    db.commit()

    # 尽力通知同进程 worker 的取消事件（跨进程场景靠 DB 状态 + 暂停监控生效）
    try:
        from tasks.worker import cancel_task
        cancel_task(task_id)
    except Exception:
        pass

    _add_log(
        "force_delete_task", _admin.username,
        f"强制删除文档任务 task_id={task_id} 文件={task.filename or ''} 原状态={old_status}"[:256],
    )
    logger.info(f"[强制删除] 管理员 {_admin.username} 删除了文档任务 task_id={task_id}")
    return {"task_id": task_id, "status": "cancelled", "message": "任务已强制删除"}


# =========================
# 模型管理 API
# =========================

# ── 模型拉取任务跟踪 ──
import threading as _threading
import subprocess as _subprocess
from datetime import datetime as _datetime

_pull_tasks: dict = {}
_pull_lock = _threading.Lock()

# ── 模型显存需求估算 (vLLM 模型，单位 GB) ──
_VLLM_VRAM_ESTIMATES = {
    "Qwen/Qwen2.5-7B-Instruct": {"fp16": 14, "int8": 7, "awq": 4},
    "Qwen/Qwen2.5-14B-Instruct": {"fp16": 28, "int8": 14, "awq": 8},
    "Qwen/Qwen2.5-14B-Instruct-AWQ": {"awq": 8},
    "Qwen/Qwen2.5-14B-Instruct-GPTQ-Int8": {"int8": 14},
    "Qwen/Qwen2.5-32B-Instruct": {"fp16": 64, "int8": 32, "awq": 18},
    "Qwen/Qwen2.5-32B-Instruct-AWQ": {"awq": 18},
    "Qwen/Qwen2.5-72B-Instruct": {"fp16": 144, "int8": 72, "awq": 40},
    "Qwen/Qwen2.5-72B-Instruct-AWQ": {"awq": 40},
}


def _estimate_vram(model_id: str) -> dict:
    """估算模型显存需求，返回 {fp16, int8, awq}"""
    # 精确匹配
    if model_id in _VLLM_VRAM_ESTIMATES:
        return _VLLM_VRAM_ESTIMATES[model_id]
    # 从模型名推断
    import re as _re
    # 匹配参数量: 7B, 14B, 32B, 72B 等
    m = _re.search(r'(\d+)B', model_id)
    if m:
        params_b = int(m.group(1))
        fp16_gb = params_b * 2  # 每 1B 参数 FP16 ≈ 2GB
        return {
            "fp16": fp16_gb,
            "int8": fp16_gb // 2,
            "awq": fp16_gb // 4,
        }
    return {"fp16": 40, "int8": 20, "awq": 10}  # 保守估算


class ModelsResponse(BaseModel):
    class Config:
        extra = "allow"


@router.get("/models")
def get_models(_admin: User = Depends(require_admin)):
    """获取可用模型列表、GPU 信息、当前配置"""
    import requests as _req

    result = {
        "current_engine": os.getenv("TRANSLATE_ENGINE", "ollama"),
        "current_ollama_model": os.getenv("MODEL", os.getenv("OLLAMA_MODEL", "translategemma:27b")),
        "current_vllm_model": os.getenv("VLLM_MODEL", "Qwen/Qwen2.5-14B-Instruct-AWQ"),
        "ollama_models": [],
        "ollama_available": False,
        "vllm_models": [],
        "vllm_available": False,
        "gpu": _check_gpu(),
    }

    # Ollama 模型列表
    try:
        ollama_url = os.getenv("OLLAMA_URL", "http://ollama:11434/api/chat")
        base = ollama_url.rsplit("/api/", 1)[0]
        r = _req.get(f"{base}/api/tags", timeout=5)
        if r.status_code == 200:
            models = r.json().get("models", [])
            result["ollama_models"] = [m.get("name", "?") for m in models]
            result["ollama_available"] = True
    except Exception:
        pass

    # vLLM 模型列表
    try:
        vllm_url = os.getenv("VLLM_URL", "http://vllm:8000/v1/chat/completions")
        base = vllm_url.rsplit("/v1/", 1)[0]
        r = _req.get(f"{base}/v1/models", timeout=5)
        if r.status_code == 200:
            models = r.json().get("data", [])
            result["vllm_models"] = [m.get("id", "?") for m in models]
            result["vllm_available"] = True
    except Exception:
        # vLLM 不可达，返回预设可用模型列表
        result["vllm_models"] = [
            "Qwen/Qwen2.5-7B-Instruct",
            "Qwen/Qwen2.5-14B-Instruct",
            "Qwen/Qwen2.5-14B-Instruct-AWQ",
            "Qwen/Qwen2.5-32B-Instruct-AWQ",
        ]

    return result


@router.post("/models/verify")
def verify_model(req: dict, _admin: User = Depends(require_admin)):
    """验证模型是否与当前 GPU 兼容"""
    engine = req.get("engine", "ollama")
    model = req.get("model", "")

    gpu = _check_gpu()

    # Ollama 模型不需要 GPU 兼容性检查
    if engine == "ollama":
        return {"compatible": True, "reason": "Ollama 引擎不强制 GPU 要求",
                "gpu": gpu, "note": "Ollama 可在 CPU 上运行"}

    # vLLM 需要 GPU
    if engine == "vllm":
        if not gpu.get("available"):
            return {"compatible": False,
                    "reason": "未检测到 NVIDIA GPU，vLLM 引擎需要 GPU 支持。请确认显卡已正确安装且 nvidia-container-toolkit 已配置。",
                    "gpu": gpu}

        vram = _estimate_vram(model)
        gpu_mem_total = gpu.get("gpus", [{}])[0].get("mem_total_mb", 0)
        gpu_mem_gb = gpu_mem_total / 1024 if gpu_mem_total > 0 else 0
        gpu_count = gpu.get("gpu_count", 1)

        # 检查量化级别
        is_awq = "AWQ" in model or "awq" in model.lower()
        is_int8 = "GPTQ-Int8" in model or "int8" in model.lower()
        if is_awq:
            required_gb = vram.get("awq", 40)
        elif is_int8:
            required_gb = vram.get("int8", 20)
        else:
            required_gb = vram.get("fp16", 40)

        total_gpu_mem = gpu_mem_gb * gpu_count

        if required_gb > total_gpu_mem * 0.92:
            return {
                "compatible": False,
                "reason": f"模型 {model} 需要约 {required_gb}GB 显存，当前 {'单卡' if gpu_count == 1 else f'{gpu_count}卡'}共 {total_gpu_mem:.0f}GB 显存，不足以运行该模型。请选择更小的模型或量化版本。",
                "required_gb": required_gb,
                "available_gb": round(total_gpu_mem, 1),
                "gpu": gpu,
            }

        return {
            "compatible": True,
            "reason": f"模型需要约 {required_gb}GB 显存，当前 {total_gpu_mem:.0f}GB 可用",
            "gpu": gpu,
        }

    return {"compatible": False, "reason": f"未知引擎: {engine}"}


class PullModelRequest(BaseModel):
    engine: str = Field(..., pattern="^(ollama|vllm)$")
    model: str = Field(..., min_length=1)


def _get_ollama_base_url() -> str:
    """获取 Ollama 基础 URL"""
    url = os.getenv("OLLAMA_URL", "http://ollama:11434/api/chat")
    # http://ollama:11434/api/chat → http://ollama:11434
    return url.rsplit("/api/", 1)[0]


@router.post("/models/pull")
def pull_model(req: PullModelRequest, _admin: User = Depends(require_admin)):
    """启动模型下载（后台线程），返回任务 ID 用于轮询进度"""
    import uuid as _uuid
    task_id = str(_uuid.uuid4())[:8]

    # 同一个模型只允许一个下载任务，避免重复占用带宽和磁盘。
    with _pull_lock:
        for existing_id, existing in _pull_tasks.items():
            if (existing.get("engine") == req.engine and existing.get("model") == req.model
                    and existing.get("status") in ("pulling", "queued")):
                return {
                    "task_id": existing_id,
                    "message": "该模型已在下载中，已复用现有任务",
                    "existing": True,
                }

    if req.engine == "vllm":
        with _pull_lock:
            _pull_tasks[task_id] = {
                "status": "done",
                "progress": 100,
                "message": "vLLM 模型由启动脚本从 HuggingFace 管理，当前未执行独立下载。",
                "engine": req.engine,
                "model": req.model,
                "started_at": _datetime.now().isoformat(),
            }
        return {"task_id": task_id, "message": "vLLM 模型由服务自动拉取"}

    # Ollama: 通过 HTTP API 后台拉取
    with _pull_lock:
        _pull_tasks[task_id] = {
            "status": "pulling",
            "progress": 0,
            "message": "正在连接 Ollama...",
            "engine": req.engine,
            "model": req.model,
            "started_at": _datetime.now().isoformat(),
        }

    def _do_pull():
        import requests as _req2
        import json as _json2
        base = _get_ollama_base_url()
        try:
            resp = _req2.post(
                f"{base}/api/pull",
                json={"name": req.model, "stream": True},
                stream=True,
                timeout=(10, 3600),  # 连接 10s，下载最长 1h
            )
            with _pull_lock:
                if task_id in _pull_tasks:
                    _pull_tasks[task_id]["response"] = resp
            if resp.status_code != 200:
                with _pull_lock:
                    _pull_tasks[task_id]["status"] = "failed"
                    _pull_tasks[task_id]["message"] = f"Ollama 返回错误: HTTP {resp.status_code}"
                return

            last_progress = 0
            saw_success = False
            for raw_line in resp.iter_lines(decode_unicode=True):
                if not raw_line:
                    continue
                line = raw_line.strip()
                try:
                    data = _json2.loads(line)
                except Exception:
                    continue

                status = data.get("status", "")
                if data.get("error"):
                    with _pull_lock:
                        _pull_tasks[task_id]["status"] = "failed"
                        _pull_tasks[task_id]["message"] = f"Ollama 下载失败: {str(data['error'])[:200]}"
                    return
                completed = data.get("completed", 0)
                total = data.get("total", 0)
                if "success" in status.lower():
                    saw_success = True

                if total > 0:
                    pct = max(last_progress, min(99, int(completed / total * 100)))
                    last_progress = pct
                    # Ollama 原生进度用 completed/total 算
                    with _pull_lock:
                        _pull_tasks[task_id]["progress"] = pct
                        _pull_tasks[task_id]["message"] = status or f"下载中 {pct}%"
                elif status:
                    # 用关键词推断进度
                    with _pull_lock:
                        msg = status[:100]
                        if "pulling" in status.lower():
                            last_progress = max(1, min(last_progress + 3, 40))
                            _pull_tasks[task_id]["progress"] = last_progress
                            _pull_tasks[task_id]["message"] = msg
                        elif "verifying" in status.lower():
                            _pull_tasks[task_id]["progress"] = 85
                            _pull_tasks[task_id]["message"] = "正在验证模型文件..."
                        elif "writing" in status.lower():
                            _pull_tasks[task_id]["progress"] = 92
                            _pull_tasks[task_id]["message"] = "正在写入模型..."
                        elif "success" in status.lower():
                            saw_success = True
                            _pull_tasks[task_id]["progress"] = 100
                            _pull_tasks[task_id]["status"] = "done"
                            _pull_tasks[task_id]["message"] = f"模型 {req.model} 下载完成"
                        else:
                            _pull_tasks[task_id]["message"] = msg

            # 正常下载必须收到 Ollama 的 success；流提前断开不能误报完成。
            with _pull_lock:
                if task_id not in _pull_tasks or _pull_tasks[task_id]["status"] in ("paused", "cancelled"):
                    return
                if _pull_tasks[task_id]["status"] == "failed":
                    return
                if saw_success:
                    _pull_tasks[task_id]["status"] = "done"
                    _pull_tasks[task_id]["progress"] = 100
                    _pull_tasks[task_id]["message"] = f"模型 {req.model} 下载完成"
                else:
                    _pull_tasks[task_id]["status"] = "failed"
                    _pull_tasks[task_id]["message"] = "下载连接提前结束，模型可能未完整下载，请重试"

        except Exception as e:
            with _pull_lock:
                if task_id in _pull_tasks:
                    if _pull_tasks[task_id].get("status") not in ("paused", "cancelled"):
                        _pull_tasks[task_id]["status"] = "failed"
                        _pull_tasks[task_id]["message"] = f"下载异常: {str(e)[:200]}"
        finally:
            try:
                resp.close()
            except Exception:
                pass
            with _pull_lock:
                if task_id in _pull_tasks:
                    _pull_tasks[task_id].pop("response", None)

    t = _threading.Thread(target=_do_pull, daemon=True)
    t.start()

    return {"task_id": task_id, "message": f"开始下载模型 {req.model}"}


@router.delete("/models/{engine}/{model:path}")
def delete_model(engine: str, model: str, _admin: User = Depends(require_admin)):
    """删除已安装模型。目前仅支持 Ollama，vLLM 模型由启动流程管理。"""
    import requests as _req3
    from urllib.parse import unquote as _unquote

    model = _unquote(model).strip()
    if engine != "ollama":
        raise HTTPException(status_code=400, detail="vLLM 模型由启动流程管理，不能在此删除")
    if not model:
        raise HTTPException(status_code=400, detail="模型名称不能为空")
    active = os.getenv("MODEL", os.getenv("OLLAMA_MODEL", "")).strip()
    if model == active:
        raise HTTPException(status_code=400, detail="不能删除当前正在使用的模型，请先切换模型")
    with _pull_lock:
        if any(t.get("engine") == engine and t.get("model") == model
               and t.get("status") in ("pulling", "queued") for t in _pull_tasks.values()):
            raise HTTPException(status_code=409, detail="该模型正在下载，暂不能删除")
    try:
        r = _req3.delete(f"{_get_ollama_base_url()}/api/delete", json={"name": model}, timeout=120)
        if r.status_code != 200:
            detail = (r.json().get("error") if r.headers.get("content-type", "").startswith("application/json") else None)
            raise HTTPException(status_code=502, detail=detail or f"Ollama 删除失败: HTTP {r.status_code}")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"无法连接 Ollama: {str(exc)[:160]}")
    _add_log("delete_model", _admin.username, f"删除 Ollama 模型: {model}")
    return {"message": f"模型 {model} 已删除", "model": model}


@router.get("/models/pull/{task_id}")
def get_pull_progress(task_id: str, _admin: User = Depends(require_admin)):
    """查询模型下载进度"""
    _cleanup_old_pull_tasks()
    with _pull_lock:
        task = _pull_tasks.get(task_id)
        if not task:
            raise HTTPException(404, "任务不存在")
        return {
            "task_id": task_id,
            "status": task["status"],
            "progress": task["progress"],
            "message": task["message"],
            "engine": task["engine"],
            "model": task["model"],
        }


@router.get("/models/pull-tasks")
def get_pull_tasks(_admin: User = Depends(require_admin)):
    """返回模型下载任务，供设置页以内嵌列表展示。"""
    _cleanup_old_pull_tasks()
    with _pull_lock:
        tasks = []
        for task_id, task in _pull_tasks.items():
            if task.get("status") == "cancelled":
                continue
            tasks.append({
                "task_id": task_id,
                "status": task.get("status", "unknown"),
                "progress": task.get("progress", 0),
                "message": task.get("message", ""),
                "engine": task.get("engine", "ollama"),
                "model": task.get("model", ""),
                "started_at": task.get("started_at"),
            })
        tasks.sort(key=lambda item: item.get("started_at") or "", reverse=True)
        return {"tasks": tasks}


class PullTaskAction(BaseModel):
    action: str = Field(..., pattern="^(pause|resume|retry|delete)$")


@router.post("/models/pull/{task_id}/action")
def pull_task_action(task_id: str, req: PullTaskAction, _admin: User = Depends(require_admin)):
    """控制模型下载任务。继续/重试会复用 Ollama 已有缓存。"""
    with _pull_lock:
        task = _pull_tasks.get(task_id)
        if not task:
            raise HTTPException(404, "任务不存在")
        status = task.get("status")
        if req.action == "pause":
            if status != "pulling":
                raise HTTPException(409, "只有下载中的任务可以暂停")
            task["status"] = "paused"
            task["message"] = "已暂停，可随时继续下载"
            response = task.get("response")
            if response:
                try:
                    response.close()
                except Exception:
                    pass
            return {"task_id": task_id, "status": "paused", "message": task["message"]}
        if req.action == "delete":
            if status == "pulling":
                response = task.get("response")
                if response:
                    try:
                        response.close()
                    except Exception:
                        pass
            task["status"] = "cancelled"
            task["message"] = "下载任务已删除"
            return {"task_id": task_id, "status": "cancelled", "message": task["message"]}
        if req.action in ("resume", "retry"):
            if status not in ("paused", "failed"):
                raise HTTPException(409, "只有已暂停或失败的任务可以继续/重试")
            engine = task.get("engine", "ollama")
            model = task.get("model", "")
        else:
            engine = model = ""

    # 重新发起拉取，Ollama 会复用本地已有分片；返回新的任务 ID。
    result = pull_model(PullModelRequest(engine=engine, model=model), _admin)
    with _pull_lock:
        if task_id in _pull_tasks:
            _pull_tasks[task_id]["status"] = "cancelled"
    return {**result, "previous_task_id": task_id, "message": "已继续下载" if req.action == "resume" else "已重新开始下载"}


# 定时清理过期任务（1小时后）
def _cleanup_old_pull_tasks():
    import time as _t3
    now = _datetime.now()
    with _pull_lock:
        to_remove = []
        for tid, task in _pull_tasks.items():
            try:
                started = _datetime.fromisoformat(task["started_at"])
                if (now - started).total_seconds() > 3600:
                    to_remove.append(tid)
            except Exception:
                to_remove.append(tid)
        for tid in to_remove:
            del _pull_tasks[tid]