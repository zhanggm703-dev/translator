# Organization: zhanggaoming
"""
翻译路由 — 文本翻译 / 文档翻译 / 任务管理 / WebSocket / 健康检查
"""
import os
import shutil
import time
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, WebSocket, WebSocketDisconnect, Query
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from loguru import logger

from auth import get_db, get_current_user, require_user
from models import User, Task
from datetime_utils import isoformat_utc
from services.websocket_manager import manager
from services.storage import download_file, upload_file, wait_for_minio
from config import (
    TEMP_DIR,
    MAX_DOCUMENT_SIZE_BYTES,
    MAX_CHUNK_SIZE_BYTES,
    MAX_DOCUMENT_CHUNKS,
    SUPPORTED_DOCUMENT_EXTENSIONS,
)


def _validate_document_filename(filename: str):
    """规范化并校验文档名，避免路径穿越和前后端格式不一致。"""
    safe_name = os.path.basename((filename or "").strip())
    if not safe_name or "\x00" in safe_name:
        raise HTTPException(400, "文件名无效")
    ext = os.path.splitext(safe_name)[1].lower()
    if ext not in SUPPORTED_DOCUMENT_EXTENSIONS:
        raise HTTPException(400, f"不支持的文件格式: {ext or '无扩展名'}")
    return safe_name, ext


def _validate_file_id(file_id: str, filename: str = ""):
    """仅允许引用本平台生成的 uploads/<UUID>.<扩展名> 对象。"""
    safe_name, ext = _validate_document_filename(filename or file_id)
    if not file_id.startswith("uploads/") or os.path.normpath(file_id) != file_id:
        raise HTTPException(400, "文件引用无效")
    object_name = file_id.rsplit("/", 1)[-1]
    stem, object_ext = os.path.splitext(object_name)
    try:
        uuid.UUID(stem)
    except (ValueError, AttributeError):
        raise HTTPException(400, "文件引用无效")
    if object_ext.lower() != ext:
        raise HTTPException(400, "文件扩展名不一致")
    return safe_name, ext


def _remove_download_file(path: str):
    """FileResponse 完成后清理本地下载临时文件。"""
    try:
        if os.path.exists(path):
            os.remove(path)
    except OSError as exc:
        logger.warning("下载临时文件清理失败: %s: %s", path, exc)


def _audit_task(action: str, current_user: Optional[User], task: Task, detail: str = ""):
    """记录任务生命周期操作；审计失败不阻断业务请求。"""
    try:
        from routes.admin_routes import _add_log
        username = current_user.username if current_user else "匿名"
        suffix = f" task_id={task.id}"
        _add_log(action, username, f"{detail}{suffix}"[:256])
    except Exception as exc:
        logger.warning("任务审计记录失败: task_id=%s error=%s", getattr(task, "id", ""), exc)

router = APIRouter(tags=["translate"])


# =========================
# Schemas
# =========================
class TranslateTextRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=50000)
    target_lang: str = Field(default="Chinese")
    source_lang: str = Field(default="auto")


class TranslateDocumentRequest(BaseModel):
    target_lang: str = Field(default="Chinese")
    source_lang: str = Field(default="auto")


class TaskResponse(BaseModel):
    id: str
    type: str
    filename: Optional[str] = None
    source_lang: str
    target_lang: str
    status: str
    progress: float
    error: Optional[str] = None
    result_path: Optional[str] = None
    created_at: Optional[str] = None

    class Config:
        from_attributes = True


class PaginatedResponse(BaseModel):
    items: list
    total: int


# =========================
# 健康检查
# =========================
_health_cache = None
_health_cache_time = 0.0
def _ping_ollama():
    import requests as _req, os as _os
    url = _os.getenv("OLLAMA_URL", "http://ollama:11434/api/chat")
    base = url.rsplit("/api/", 1)[0]
    try:
        r = _req.get(f"{base}/api/tags", timeout=3)
        return "ok" if r.status_code == 200 else f"HTTP {r.status_code}"
    except Exception as e:
        return str(e)[:80]

def _ping_db():
    try:
        from database import SessionLocal
        from sqlalchemy import text
        db = SessionLocal()
        db.execute(text("SELECT 1"))
        db.close()
        return "ok"
    except Exception as e:
        return str(e)[:80]

def _ping_redis():
    import redis as _redis, os as _os
    try:
        host = _os.getenv("REDIS_HOST", "redis")
        r = _redis.Redis(host=host, port=6379, socket_connect_timeout=2, socket_timeout=2)
        r.ping()
        return "ok"
    except Exception as e:
        return str(e)[:80]

def _ping_minio():
    import os as _os
    try:
        from minio import Minio as _Minio
        ep = _os.getenv("MINIO_ENDPOINT", "minio:9000")
        ak = _os.getenv("MINIO_ACCESS_KEY", "minioadmin")
        sk = _os.getenv("MINIO_SECRET_KEY", "minioadmin")
        c = _Minio(ep, access_key=ak, secret_key=sk, secure=False)
        c.list_buckets()
        return "ok"
    except Exception as e:
        return str(e)[:80]


@router.get("/api/health")
def health_check():
    global _health_cache, _health_cache_time
    now = time.time()
    if _health_cache is not None and (now - _health_cache_time) < 15:
        return _health_cache

    import os as _os
    result = {
        "status": "ok",
        "service": "translator-backend",
        "api": "ok",
        "database": _ping_db(),
        "redis": _ping_redis(),
        "minio": _ping_minio(),
        "engine": _os.getenv("TRANSLATE_ENGINE", "ollama"),
        "engine_status": _ping_ollama(),
    }
    _health_cache = result
    _health_cache_time = now
    return result


# =========================
# 文本翻译（支持 /api/translate 和 /api/translate/text）
# =========================

_MAX_CONCURRENT_PER_USER = 5  # 每用户同时最多 5 个任务


def _check_user_concurrency(user_id: int):
    """检查用户当前未完成任务数（以 DB 为准，避免 Redis 计数泄漏导致误判"已达上限"）。"""
    if not user_id:
        return
    try:
        from database import SessionLocal
        db = SessionLocal()
        try:
            count = db.query(Task).filter(
                Task.user_id == user_id,
                Task.status.in_(["pending", "queued", "running", "paused", "retrying"]),
            ).count()
        finally:
            db.close()
        if count >= _MAX_CONCURRENT_PER_USER:
            raise HTTPException(429, f"当前翻译任务已达上限（{_MAX_CONCURRENT_PER_USER}个），请等待任务完成")
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"用户并发检查失败，降级放行: {e}")


def _dec_user_concurrency(user_id: int):
    """兼容保留：DB 权威计数随任务状态自动变化，无需手动递减。"""
    return


def _create_text_task(text, target_lang, source_lang, current_user, db):
    user_id = current_user.id if current_user else None
    _check_user_concurrency(user_id)

    task_id = str(uuid.uuid4())

    task = Task(
        id=task_id,
        user_id=user_id,
        type="text",
        source_lang=source_lang,
        target_lang=target_lang,
        status="pending",
    )
    db.add(task)
    db.commit()

    # 投递到 Celery 异步翻译
    from tasks.worker import translate_text_task
    from app.trace import get_trace_id
    trace_id = get_trace_id() or ""
    translate_text_task.apply_async(args=[text, target_lang, source_lang, task_id, trace_id], task_id=task_id)

    try:
        from routes.admin_routes import _add_log
        uname = current_user.username if current_user else "匿名"
        _add_log("translate_text", uname, f"文本翻译 {text[:30]}...")
    except Exception:
        pass

    return {"task_id": task_id, "status": "pending"}


@router.post("/api/translate/text")
def translate_text(
    req: TranslateTextRequest,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    return _create_text_task(req.text, req.target_lang, req.source_lang, current_user, db)


@router.post("/api/translate")
def translate_text_alias(
    req: TranslateTextRequest,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """前端 /api/translate 别名"""
    return _create_text_task(req.text, req.target_lang, req.source_lang, current_user, db)


# =========================
# 文档翻译
# =========================
@router.post("/api/translate/document")
async def translate_document(
    file: UploadFile = File(...),
    target_lang: str = Query(default="Chinese"),
    source_lang: str = Query(default="auto"),
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    return await _handle_document_upload(file, target_lang, source_lang, current_user, db)


@router.post("/api/document")
async def translate_document_alias(
    file: Optional[UploadFile] = File(default=None),
    file_id: Optional[str] = Form(default=None),
    target_lang: str = Form(default="Chinese"),
    source_lang: str = Form(default="auto"),
    filename: Optional[str] = Form(default=None),
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """前端 /api/document — 支持文件直传或 file_id 引用"""
    if file and file.filename:
        return await _handle_document_upload(file, target_lang, source_lang, current_user, db)

    if file_id:
        # 分片上传已完成，file_id 是 MinIO object name
        safe_filename, ext = _validate_file_id(file_id, filename or file_id)
        user_id = current_user.id if current_user else None
        # R1: 校验 file_id 归属当前用户，禁止仅凭 file_id 引用他人文件
        if not db.query(Task).filter(Task.file_id == file_id, Task.user_id == user_id).first():
            raise HTTPException(403, "无权引用该文件")
        _check_user_concurrency(user_id)
        from routes.admin_routes import _read_concurrency_limit, incr_concurrency_active, decr_concurrency_active
        limit = _read_concurrency_limit()
        active = incr_concurrency_active()
        if active > limit:
            decr_concurrency_active()
            _dec_user_concurrency(user_id)
            raise HTTPException(429, f"文档翻译并发已满（{limit}个），请等待其他任务完成后再试")
        task_id = str(uuid.uuid4())
        submitted = False
        task = None
        try:
            task = Task(
                id=task_id,
                user_id=user_id,
                type="document",
                file_id=file_id,
                filename=safe_filename,
                source_lang=source_lang,
                target_lang=target_lang,
                status="pending",
            )
            db.add(task)
            db.commit()

            from tasks.worker import translate_document_task
            from app.trace import get_trace_id
            trace_id = get_trace_id() or ""
            translate_document_task.apply_async(
                args=[file_id, target_lang, source_lang, task_id, safe_filename, trace_id],
                task_id=task_id,
            )
            submitted = True
            return {"task_id": task_id, "status": "pending", "filename": safe_filename}
        except Exception as exc:
            try:
                if task is not None:
                    task.status = "failed"
                    task.error = f"任务投递失败: {str(exc)[:500]}"
                    db.commit()
            except Exception:
                db.rollback()
            raise
        finally:
            if not submitted:
                decr_concurrency_active()
                _dec_user_concurrency(user_id)

    raise HTTPException(400, "请提供文件或 file_id")


async def _handle_document_upload(file, target_lang, source_lang, current_user, db):
    safe_filename, ext = _validate_document_filename(file.filename)

    # ── 全局文档翻译并发检查 ──
    from routes.admin_routes import _read_concurrency_limit, incr_concurrency_active
    user_id = current_user.id if current_user else None
    _check_user_concurrency(user_id)
    limit = _read_concurrency_limit()
    active = incr_concurrency_active()
    if active > limit:
        from routes.admin_routes import decr_concurrency_active
        decr_concurrency_active()  # 超限回退
        _dec_user_concurrency(user_id)
        raise HTTPException(429, f"文档翻译并发已满（{limit}个），请等待其他任务完成后再试")

    task_id = str(uuid.uuid4())
    tmp_path = f"{TEMP_DIR}/{task_id}{ext}"
    submitted = False
    try:
        os.makedirs(TEMP_DIR, exist_ok=True)
        content = await file.read(MAX_DOCUMENT_SIZE_BYTES + 1)
        if len(content) > MAX_DOCUMENT_SIZE_BYTES:
            raise HTTPException(413, f"文件大小不能超过 {MAX_DOCUMENT_SIZE_BYTES // (1024 * 1024)}MB")
        with open(tmp_path, "wb") as f:
            f.write(content)

        wait_for_minio()
        object_name = f"uploads/{task_id}{ext}"
        upload_file(tmp_path, object_name)

        task = Task(
            id=task_id,
            user_id=user_id,
            type="document",
            file_id=object_name,
            filename=safe_filename,
            source_lang=source_lang,
            target_lang=target_lang,
            status="pending",
        )
        db.add(task)
        db.commit()

        from tasks.worker import translate_document_task
        from app.trace import get_trace_id
        trace_id = get_trace_id() or ""
        translate_document_task.apply_async(
            args=[object_name, target_lang, source_lang, task_id, safe_filename, trace_id],
            task_id=task_id,
        )
        submitted = True
        return {"task_id": task_id, "status": "pending", "filename": safe_filename}
    except Exception:
        if not submitted:
            try:
                from routes.admin_routes import decr_concurrency_active
                decr_concurrency_active()
            except Exception:
                pass
            _dec_user_concurrency(user_id)
        raise
    finally:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError as exc:
            logger.warning("上传临时文件清理失败: %s: %s", tmp_path, exc)


# =========================
# 分片上传
# =========================
@router.post("/api/upload_chunk")
async def upload_chunk(
    file: UploadFile = File(...),
    task_id: str = Query(...),
    chunk_index: int = Query(...),
    total_chunks: int = Query(...),
    filename: str = Query(...),
    target_lang: str = Query(default="Chinese"),
    source_lang: str = Query(default="auto"),
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """分片上传 —— 暂存到 /tmp，最后一片触发翻译"""
    safe_filename, ext = _validate_document_filename(filename)
    try:
        uuid.UUID(task_id)
    except (ValueError, AttributeError):
        raise HTTPException(400, "task_id 无效")
    if total_chunks < 1 or total_chunks > MAX_DOCUMENT_CHUNKS:
        raise HTTPException(400, f"分片数量无效，最多允许 {MAX_DOCUMENT_CHUNKS} 片")
    if chunk_index < 0 or chunk_index >= total_chunks:
        raise HTTPException(400, "chunk_index 超出范围")

    os.makedirs(TEMP_DIR, exist_ok=True)
    chunk_path = f"{TEMP_DIR}/{task_id}_{chunk_index}"
    content = await file.read(MAX_CHUNK_SIZE_BYTES + 1)
    if len(content) > MAX_CHUNK_SIZE_BYTES:
        raise HTTPException(413, f"单个分片不能超过 {MAX_CHUNK_SIZE_BYTES // (1024 * 1024)}MB")
    with open(chunk_path, "wb") as f:
        f.write(content)

    if chunk_index == total_chunks - 1:
        # 最后一片：合并所有分片 → 触发翻译
        chunk_paths = [f"{TEMP_DIR}/{task_id}_{i}" for i in range(total_chunks)]
        missing_chunks = [i for i, path in enumerate(chunk_paths) if not os.path.exists(path)]
        if missing_chunks:
            logger.warning(f"分片缺失: {missing_chunks}")
            raise HTTPException(400, f"分片不完整，缺少 {len(missing_chunks)} 个分片")

        # R1: 防止复用已存在的 task_id 覆盖他人 MinIO 对象
        if db.query(Task).filter(Task.id == task_id).first():
            raise HTTPException(409, "任务ID已存在")

        # ── 全局文档翻译并发检查 ──
        from routes.admin_routes import _read_concurrency_limit, incr_concurrency_active
        user_id = current_user.id if current_user else None
        _check_user_concurrency(user_id)
        limit = _read_concurrency_limit()
        active = incr_concurrency_active()
        if active > limit:
            from routes.admin_routes import decr_concurrency_active
            decr_concurrency_active()
            _dec_user_concurrency(user_id)
            raise HTTPException(429, f"文档翻译并发已满（{limit}个），请等待其他任务完成后再试")

        merged_path = f"{TEMP_DIR}/{task_id}{ext}"
        submitted = False
        object_name = None
        try:
            with open(merged_path, "wb") as out:
                for cp in chunk_paths:
                    with open(cp, "rb") as inp:
                        shutil.copyfileobj(inp, out)
            if os.path.getsize(merged_path) > MAX_DOCUMENT_SIZE_BYTES:
                raise HTTPException(413, f"文件大小不能超过 {MAX_DOCUMENT_SIZE_BYTES // (1024 * 1024)}MB")
            for cp in chunk_paths:
                os.remove(cp)
        except Exception:
            try:
                from routes.admin_routes import decr_concurrency_active
                decr_concurrency_active()
            except Exception:
                pass
            _dec_user_concurrency(user_id)
            raise

        user_id = current_user.id if current_user else None
        try:
            wait_for_minio()
            object_name = f"uploads/{task_id}{ext}"
            upload_file(merged_path, object_name)

            task = Task(
                id=task_id,
                user_id=user_id,
                type="document",
                file_id=object_name,
                filename=safe_filename,
                source_lang=source_lang,
                target_lang=target_lang,
                status="pending",
            )
            db.add(task)
            db.commit()

            # 投递到 Celery 异步翻译
            from tasks.worker import translate_document_task
            from app.trace import get_trace_id
            trace_id = get_trace_id() or ""
            translate_document_task.apply_async(
                args=[object_name, target_lang, source_lang, task_id, safe_filename, trace_id],
                task_id=task_id,
            )
            submitted = True
            return {"task_id": task_id, "status": "pending", "filename": safe_filename}
        except Exception as exc:
            try:
                if 'task' in locals() and task is not None:
                    task.status = "failed"
                    task.error = f"任务投递失败: {str(exc)[:500]}"
                    db.commit()
            except Exception:
                db.rollback()
            raise
        finally:
            try:
                if os.path.exists(merged_path):
                    os.remove(merged_path)
            except OSError:
                pass
            if not submitted:
                from routes.admin_routes import decr_concurrency_active
                decr_concurrency_active()
                _dec_user_concurrency(user_id)

    return {"task_id": task_id, "chunk_index": chunk_index, "status": "received"}


# =========================
# 下载翻译结果
# =========================
@router.get("/api/translate/download/{task_id}")
def download_result(task_id: str, db: Session = Depends(get_db),
                    current_user: User = Depends(require_user)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "任务不存在")
    if task.user_id != current_user.id:
        raise HTTPException(403, "无权下载")
    if task.status != "done" or not task.result_path:
        raise HTTPException(400, "翻译尚未完成或结果不可用")

    wait_for_minio()
    local_path = f"{TEMP_DIR}/download_{task_id}_{uuid.uuid4().hex}"
    os.makedirs(TEMP_DIR, exist_ok=True)
    download_file(task.result_path, local_path)
    _audit_task("download_result", current_user, task, f"下载结果：{task.filename or task.id}")

    from fastapi.responses import FileResponse
    from starlette.background import BackgroundTask
    export_name = task.filename or "translated.txt"
    return FileResponse(
        local_path,
        filename=f"translated_{export_name}",
        media_type="application/octet-stream",
        background=BackgroundTask(_remove_download_file, local_path),
    )


# =========================
# 任务列表（支持分页）
# =========================
@router.get("/api/tasks")
def list_tasks(
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, le=200),
    status: Optional[str] = Query(default=None),
    type: Optional[str] = Query(default=None),
    filename: Optional[str] = Query(default=None),
):
    query = db.query(Task).filter(Task.user_id == current_user.id)
    if status:
        query = query.filter(Task.status == status)
    if type:
        query = query.filter(Task.type == type)
    if filename:
        query = query.filter(Task.filename.contains(filename))

    total = query.count()
    items = query.order_by(Task.created_at.desc()).offset(skip).limit(limit).all()

    return {
        "items": [
            {
                "id": t.id,
                "type": t.type,
                "filename": t.filename,
                "source_lang": t.source_lang,
                "target_lang": t.target_lang,
                "status": t.status,
                "progress": t.progress,
                "error": t.error,
                "result_path": t.result_path,
                "created_at": isoformat_utc(t.created_at),
            }
            for t in items
        ],
        "total": total,
    }


# =========================
# 任务详情
# =========================
@router.get("/api/tasks/{task_id}")
def get_task(task_id: str, db: Session = Depends(get_db),
             current_user: User = Depends(require_user)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "任务不存在")
    if task.user_id != current_user.id:
        raise HTTPException(403, "无权访问")
    return {
        "id": task.id,
        "type": task.type,
        "filename": task.filename,
        "source_lang": task.source_lang,
        "target_lang": task.target_lang,
        "status": task.status,
        "progress": task.progress,
        "error": task.error,
        "result": task.result_path,  # 前端期望 result 字段
        "result_path": task.result_path,
        "created_at": isoformat_utc(task.created_at),
    }


@router.get("/api/tasks/{task_id}/preview")
def preview_task(task_id: str, db: Session = Depends(get_db),
                 current_user: User = Depends(require_user)):
    """返回任务翻译结果的前 30 条原文/译文对，用于预览对比。"""
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "任务不存在")
    if task.user_id != current_user.id:
        raise HTTPException(403, "无权访问")

    if task.status != "done":
        return {"items": [], "note": "任务未完成"}

    items = []
    if not task.file_id:
        return {"items": [], "note": "原始文件不可用（旧任务未记录 file_id），请重新上传翻译"}

    try:
        from services.storage import download_file
        import tempfile, os
        ext = os.path.splitext(task.file_id or task.filename or "")[1] or ".pptx"
        temp_paths = []

        with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf_in:
            temp_paths.append(tf_in.name)
            download_file(task.file_id, tf_in.name)
            with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tf_out:
                temp_paths.append(tf_out.name)
                download_file(task.result_path, tf_out.name)

                # 提取原文和译文的前 30 条文本
                originals = _extract_texts(tf_in.name, ext)
                translateds = _extract_texts(tf_out.name, ext)

                for i in range(min(len(originals), len(translateds), 30)):
                    items.append({
                        "original": originals[i],
                        "translated": translateds[i],
                    })
    except Exception as e:
        logger.warning(f"预览提取失败: {e}")
    finally:
        for temp_path in locals().get("temp_paths", []):
            try:
                if os.path.exists(temp_path):
                    os.unlink(temp_path)
            except OSError:
                logger.debug("预览临时文件清理失败: %s", temp_path)

    return {"items": items}


def _extract_texts(filepath: str, ext: str) -> list:
    """从文档中提取所有文本（仅文本，不涉及翻译）。"""
    texts = []
    try:
        if ext == ".pptx":
            from pptx import Presentation
            from pptx.shapes.group import GroupShape
            prs = Presentation(filepath)
            for slide in prs.slides:
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        for p in shape.text_frame.paragraphs:
                            t = p.text.strip()
                            if t: texts.append(t)
                    if shape.has_table:
                        for row in shape.table.rows:
                            for cell in row.cells:
                                t = cell.text.strip()
                                if t: texts.append(t)
                    if isinstance(shape, GroupShape):
                        for child in shape.shapes:
                            if child.has_text_frame:
                                for p in child.text_frame.paragraphs:
                                    t = p.text.strip()
                                    if t: texts.append(t)
        elif ext == ".docx":
            from docx import Document
            doc = Document(filepath)
            for p in doc.paragraphs:
                t = p.text.strip()
                if t: texts.append(t)
        elif ext in (".xlsx", ".xlsm"):
            from openpyxl import load_workbook
            wb = load_workbook(filepath, data_only=True)
            for name in wb.sheetnames:
                ws = wb[name]
                for row in ws.iter_rows():
                    for cell in row:
                        if cell.value and isinstance(cell.value, str) and cell.value.strip():
                            texts.append(cell.value.strip())
    except Exception:
        pass
    return texts


# =========================
# 取消任务
# =========================
_TASK_ACTIVE_STATES = {"pending", "queued", "running", "retrying", "paused"}


@router.post("/api/tasks/{task_id}/cancel")
def cancel_translation(task_id: str, db: Session = Depends(get_db),
                       current_user: User = Depends(require_user)):
    from tasks.celery_app import celery_app
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "任务不存在")
    if task.user_id != current_user.id:
        raise HTTPException(403, "无权操作")
    if task.status not in _TASK_ACTIVE_STATES:
        raise HTTPException(400, f"当前任务状态为 {task.status}，不能取消")
    # P2-7: 原子状态迁移，防止与 worker 的 done 竞争（仅当仍为活动状态才置 cancelled）
    from sqlalchemy import update as _sql_update
    res = db.execute(
        _sql_update(Task)
        .where(Task.id == task_id, Task.status.in_(list(_TASK_ACTIVE_STATES)))
        .values(status="cancelled")
    )
    db.commit()
    if res.rowcount == 0:
        db.refresh(task)
        raise HTTPException(400, f"当前任务状态为 {task.status}，无法取消（可能已完成）")
    db.refresh(task)
    _audit_task("cancel_task", current_user, task, "取消翻译任务")
    # 真正 kill Celery worker 中的任务（协作式，terminate=False 避免污染结果序列化）
    try:
        celery_app.control.revoke(task_id, terminate=False)
    except Exception as e:
        logger.warning(f"revoke 失败 task={task_id}: {e}")  # P2-7: 记录失败不静默
    return {"message": "任务已取消"}


# =========================
# 暂停 / 恢复
# =========================
@router.post("/api/tasks/{task_id}/pause")
def pause_task(task_id: str, db: Session = Depends(get_db),
               current_user: User = Depends(require_user)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "任务不存在")
    if task.user_id != current_user.id:
        raise HTTPException(403, "无权操作")
    if task.status not in {"pending", "queued", "running", "retrying"}:
        raise HTTPException(400, f"当前任务状态为 {task.status}，不能暂停")
    task.status = "paused"
    db.commit()
    _audit_task("pause_task", current_user, task, "暂停翻译任务")
    return {"message": "任务已暂停"}


@router.post("/api/tasks/{task_id}/resume")
def resume_task(task_id: str, db: Session = Depends(get_db),
                current_user: User = Depends(require_user)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "任务不存在")
    if task.user_id != current_user.id:
        raise HTTPException(403, "无权操作")
    if task.status != "paused":
        raise HTTPException(400, f"当前任务状态为 {task.status}，不能恢复")

    task.status = "running"
    db.commit()
    _audit_task("resume_task", current_user, task, "恢复翻译任务")

    # 只在任务未在运行时重新派发（断点续跑）。正在跑的任务只需改状态让 check_paused 放行。
    # pause→resume：Worker 正在暂停检查中，改完状态最多 5 秒内放行。

    return {"message": "任务已恢复"}


# =========================
# 删除任务
# =========================
@router.delete("/api/tasks/{task_id}")
def delete_task(task_id: str, db: Session = Depends(get_db),
                current_user: User = Depends(require_user)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "任务不存在")
    if task.user_id != current_user.id:
        raise HTTPException(403, "无权操作")
    if task.status in {"running", "retrying"}:
        raise HTTPException(400, "任务正在执行，请先取消后再删除")
    if task.status in {"pending", "queued", "paused"}:
        try:
            from tasks.celery_app import celery_app
            celery_app.control.revoke(task_id, terminate=False)
        except Exception:
            pass
    # P1-3: 删除 MinIO 原文件与结果文件；失败则保留任务记录以便重试（避免孤儿失追踪）
    from services.storage import delete_file
    objects = [o for o in (task.file_id, task.result_path) if o]
    failed = []
    for obj in objects:
        try:
            delete_file(obj)
        except Exception as e:
            failed.append(f"{obj}: {str(e)[:120]}")
    if failed:
        task.error = ("文件清理失败，请重试删除: " + "; ".join(failed))[:500]
        db.commit()
        raise HTTPException(500, "文件清理失败，已保留任务记录，可重试删除")
    filename = task.filename or task.id
    db.delete(task)
    db.commit()
    _audit_task("delete_task", current_user, task, f"删除任务 {filename}")
    return {"message": "已删除"}


# =========================
# 重试失败任务
# =========================
@router.post("/api/tasks/{task_id}/retry")
def retry_task(task_id: str, db: Session = Depends(get_db),
               current_user: User = Depends(require_user)):
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "任务不存在")
    if task.user_id != current_user.id:
        raise HTTPException(403, "无权操作")
    if task.status != "failed":
        raise HTTPException(400, "只能重试失败的任务")
    if not task.file_id:
        raise HTTPException(400, "任务缺少文件信息，无法重试")

    # 清除断点，从头开始翻译
    try:
        from services.checkpoint import delete_checkpoint
        delete_checkpoint(task_id)
    except Exception:
        pass

    # 重置状态并重新提交 Celery 任务
    task.status = "queued"
    task.progress = 0
    task.error = None
    task.retry_count = 0
    db.commit()
    _audit_task("retry_task", current_user, task, "重试翻译任务")

    from tasks.worker import translate_document_task
    from app.trace import get_trace_id
    trace_id = get_trace_id() or ""
    translate_document_task.apply_async(
        args=[task.file_id, task.target_lang, task.source_lang, task_id,
              task.filename or task.file_id, trace_id],
        task_id=task_id
    )

    return {"message": "已重新提交翻译任务", "task_id": task_id, "status": "queued"}


# =========================
# WebSocket — 任务进度推送
# =========================
@router.post("/api/tasks/{task_id}/ws-ticket")
def issue_ws_ticket(task_id: str, db: Session = Depends(get_db),
                    current_user: User = Depends(require_user)):
    """P1-1: 签发一次性短期 WebSocket 票据（绑定任务 + 用户，30s 有效，用后即焚）。"""
    task = db.query(Task).filter(Task.id == task_id).first()
    if not task:
        raise HTTPException(404, "任务不存在")
    if task.user_id != current_user.id:
        raise HTTPException(403, "无权订阅该任务")
    from auth import _revoke_store
    store = _revoke_store()
    if store is None:
        raise HTTPException(503, "服务暂不可用")
    import secrets
    import json as _json
    ticket = secrets.token_urlsafe(24)
    store.setex(f"ws_ticket:{ticket}", 30, _json.dumps({"task_id": task_id, "user_id": current_user.id}))
    return {"ticket": ticket, "expires_in": 30}


@router.websocket("/ws/{task_id}")
async def websocket_endpoint(websocket: WebSocket, task_id: str, ticket: str = Query(None)):
    # P1-1: 一次性短期票据认证 + 绑定任务（不再接受长期 JWT）
    if not ticket:
        await websocket.close(code=4001)
        return
    import json as _json
    try:
        from auth import _revoke_store
        store = _revoke_store()
        if store is None:
            await websocket.close(code=4001)  # fail-closed
            return
        try:
            raw = store.getdel(f"ws_ticket:{ticket}")  # 原子取+删，防重放
        except AttributeError:
            pipe = store.pipeline()
            pipe.get(f"ws_ticket:{ticket}"); pipe.delete(f"ws_ticket:{ticket}")
            raw = pipe.execute()[0]
        if not raw:
            await websocket.close(code=4003)  # 票据无效/过期/已用
            return
        info = _json.loads(raw)
        if info.get("task_id") != task_id:
            await websocket.close(code=4003)  # 票据与任务不匹配
            return
    except Exception:
        await websocket.close(code=4001)
        return

    await manager.connect(websocket, task_id)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        manager.disconnect(websocket, task_id)
    except Exception:
        manager.disconnect(websocket, task_id)