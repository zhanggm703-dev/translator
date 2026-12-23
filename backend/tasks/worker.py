# Organization: zhanggaoming
import os
import uuid
import glob
import time
import re
import shutil
import threading
from celery import Task
from tasks.celery_app import celery_app
from models import Task as TaskModel
from database import SessionLocal
from services.translator import translate, process_txt_task
from services.websocket_manager import manager
from loguru import logger
from app.trace import set_trace_id

from document_processors.word_processor import translate_docx
from document_processors.ppt_processor import translate_pptx
from document_processors.excel_processor import translate_excel
from services.storage import download_file, upload_file
from config import TEMP_DIR

# ── 全局取消映射：task_id → threading.Event ──
_cancel_events: dict = {}
_cancel_requested: set = set()  # 记录被外部取消的任务（与暂停区分）
_cancel_lock = threading.Lock()


def get_cancel_event(task_id: str) -> threading.Event:
    """获取或创建一个取消事件"""
    with _cancel_lock:
        if task_id not in _cancel_events:
            _cancel_events[task_id] = threading.Event()
        return _cancel_events[task_id]


def cancel_task(task_id: str):
    """取消指定任务的 Ollama 请求。设置取消标记，不清除事件（任务结束时再清理）。"""
    with _cancel_lock:
        evt = _cancel_events.get(task_id)
        if not evt:
            evt = threading.Event()
            _cancel_events[task_id] = evt
        evt.set()
        _cancel_requested.add(task_id)  # 标记为外部取消


def is_cancel_requested(task_id: str) -> bool:
    """检查是否被外部取消过"""
    with _cancel_lock:
        return task_id in _cancel_requested


def cleanup_cancel_event(task_id: str):
    """任务完成后清理取消事件"""
    with _cancel_lock:
        _cancel_events.pop(task_id, None)
        _cancel_requested.discard(task_id)


def _start_pause_monitor(task_id: str, cancel_evt: threading.Event) -> threading.Event:
    """启动后台暂停监控线程。

    每 3 秒轮询 DB 中任务状态：
    - 检测到 paused → 设置 cancel_evt（中断当前 Ollama 流式请求）
    - 检测到 running → 清除 cancel_evt（允许后续请求继续）

    返回 stop_event，调用 .set() 可停止监控线程。
    解决核心问题：Worker 卡在 Ollama stream 的 iter_lines() 中时，
    同步的 check_paused() 无法被调用，后台线程通过 cancel_evt 信号
    让 stream 循环内的 cancel_event.is_set() 检测到暂停。
    """
    stop_event = threading.Event()

    def _monitor():
        db = SessionLocal()
        try:
            while not stop_event.is_set():
                time.sleep(3)
                try:
                    task = db.query(TaskModel).filter(TaskModel.id == task_id).first()
                    if task is not None:
                        if task.status == "paused":
                            cancel_evt.set()
                            logger.debug(f"[暂停监控] task_id={task_id} 检测到暂停，设置 cancel_event")
                        elif task.status == "cancelled":
                            # 管理员强制删除：中断卡在 Ollama 流式请求中的任务
                            cancel_evt.set()
                            logger.info(f"[暂停监控] task_id={task_id} 检测到强制取消，中断任务")
                        elif task.status == "running" and not is_cancel_requested(task_id):
                            # 仅当非外部取消时清除（避免覆盖 cancel_task 的设置）
                            if cancel_evt.is_set():
                                cancel_evt.clear()
                                logger.debug(f"[暂停监控] task_id={task_id} 检测到恢复，清除 cancel_event")
                    db.expire_all()  # 强制下次查询走 DB，避免 SQLAlchemy 缓存
                except Exception as e:
                    logger.debug(f"[暂停监控] task_id={task_id} DB 查询异常: {e}")
                    try:
                        db.rollback()
                    except Exception:
                        pass
        finally:
            db.close()

    t = threading.Thread(target=_monitor, daemon=True, name=f"pause-monitor-{task_id}")
    t.start()
    logger.info(f"[暂停监控] task_id={task_id} 后台监控线程已启动")
    return stop_event


class DatabaseTask(Task):
    _db = None

    @property
    def db(self):
        if self._db is None:
            self._db = SessionLocal()
        return self._db

    def after_return(self, status, retval, task_id, args, kwargs, einfo):
        if self._db:
            try:
                # 确保回滚任何未提交的事务
                self._db.rollback()
            except Exception:
                pass
            finally:
                self._db.close()
                self._db = None


def _atomic_mark_done(db, task_id, **values):
    """P2-7: 原子标记 done（仅当任务未被取消），返回是否成功。
    使用条件 UPDATE 防止取消与完成互相覆盖。"""
    from sqlalchemy import update as _u
    from datetime import datetime as _dt
    # Task 模型列名为 result_path；对外的 result 参数需映射（与 update_task 一致）
    if "result" in values:
        values["result_path"] = values.pop("result")
    values.setdefault("updated_at", _dt.utcnow())
    res = db.execute(_u(TaskModel).where(TaskModel.id == task_id, TaskModel.status != "cancelled").values(**values))
    db.commit()
    return res.rowcount > 0


def update_task(db, task, status=None, progress=None, error=None, result=None, retry_count=None):
    changed = False
    if status:
        task.status = status
        changed = True
    if progress is not None:
        task.progress = progress
        changed = True
    if error:
        task.error = error
        changed = True
    if result:
        task.result_path = result
        changed = True
    if retry_count is not None:
        task.retry_count = retry_count
        changed = True
    if changed:
        try:
            db.commit()
        except Exception:
            # 连接断开时回滚并重试一次
            try:
                db.rollback()
            except Exception:
                pass
            # 重建连接后重试提交
            try:
                db.commit()
            except Exception:
                logger.exception("update_task 提交失败，已重试")
                try:
                    db.rollback()
                except Exception:
                    pass


def push_progress(task_id, progress, status, result=None, error=None, detail=None, stage=None):
    try:
        manager.send_progress(task_id, progress, status, result=result, error=error, detail=detail, stage=stage)
    except Exception as e:
        logger.warning(f"进度推送失败: {e}")


def _audit_worker(username: str, action: str, detail: str, status: str = "success"):
    """worker 进程写任务生命周期审计日志（跨进程写 DB，失败不阻断任务）。"""
    try:
        from routes.admin_routes import _add_log
        _add_log(action, username, (detail or "")[:256], status=status)
    except Exception as exc:
        logger.debug(f"[审计] worker 写日志失败: {exc}")


def _task_username(db, task) -> str:
    """获取任务所属用户名（用于审计日志展示），失败降级为匿名。"""
    try:
        if task is None or task.user_id is None:
            return "匿名"
        from models import User as UserModel
        u = db.query(UserModel).filter(UserModel.id == task.user_id).first()
        return u.username if u else f"user#{task.user_id}"
    except Exception:
        return "匿名"



@celery_app.task(base=DatabaseTask, bind=True)
def translate_text_task(self, text, target_lang, source_lang, task_id, trace_id=""):
    from config import MAX_TRANSLATE_RETRIES, RETRY_BACKOFF_BASE
    import time as _time
    set_trace_id(trace_id)
    db = self.db

    logger.info(f"[文本翻译] task_id={task_id} trace={trace_id} 开始")

    task = db.query(TaskModel).filter(TaskModel.id == task_id).first()
    if not task:
        logger.error(f"Task {task_id} 不存在")
        return
    if task.status == "cancelled":
        logger.info(f"[文本翻译] task_id={task_id} 已取消，跳过执行")
        return

    _task_uname = _task_username(db, task)
    _audit_worker(_task_uname, "task_text_start", f"开始翻译文本（{len(text)} 字）")

    cancel_evt = get_cancel_event(task_id)
    last_error = None

    # 启动后台暂停监控
    _pause_monitor_stop = _start_pause_monitor(task_id, cancel_evt)

    try:
        for attempt in range(MAX_TRANSLATE_RETRIES + 1):
            try:
                if attempt == 0:
                    update_task(db, task, status="running", progress=10)
                    push_progress(task_id, 10, "running")
                else:
                    update_task(db, task, status="retrying", retry_count=attempt)
                    push_progress(task_id, 5, "retrying", detail=f"重试 {attempt}/{MAX_TRANSLATE_RETRIES}")

                result = translate(text, target_lang, source_lang, cancel_event=cancel_evt, user_id=task.user_id)

                if is_cancel_requested(task_id) or task.status == "cancelled":
                    update_task(db, task, status="cancelled", error="任务已取消")
                    push_progress(task_id, task.progress or 0, "cancelled", error="任务已取消")
                    return

                # P2-7: 原子标记 done（仅在未取消时），失败说明已被取消
                if not _atomic_mark_done(db, task_id, status="done", progress=100, result=result):
                    push_progress(task_id, task.progress or 0, "cancelled", error="任务已取消")
                    _audit_worker(_task_uname, "task_text_cancelled", "文本翻译已取消")
                    return
                push_progress(task_id, 100, "done", result=result)
                logger.info(f"[文本翻译] task_id={task_id} 完成 (attempt={attempt+1})")
                _audit_worker(_task_uname, "task_text_done", "文本翻译完成")
                # 翻译完成后投递术语校准（默认关闭；设 ENABLE_TERM_CALIBRATION=1 且算力足够时启用）
                if os.getenv("ENABLE_TERM_CALIBRATION", "0") == "1":
                    try:
                        celery_app.send_task('tasks.term_tasks.calibrate_terms_task', countdown=120)
                    except Exception as _e:
                        logger.debug(f"[术语校准] 投递失败: {_e}")
                return result

            except Exception as e:
                last_error = e
                if is_cancel_requested(task_id) or task.status == "cancelled":
                    update_task(db, task, status="cancelled", error="任务已取消")
                    push_progress(task_id, task.progress or 0, "cancelled", error="任务已取消")
                    return
                if attempt < MAX_TRANSLATE_RETRIES:
                    wait = RETRY_BACKOFF_BASE * (2 ** attempt)
                    logger.warning(f"[文本翻译] task_id={task_id} 第{attempt+1}次失败，{wait}s后重试: {e}")
                    _time.sleep(wait)
                else:
                    logger.exception(f"[文本翻译] task_id={task_id} 全部{MAX_TRANSLATE_RETRIES+1}次尝试失败")
                    try:
                        db.rollback()
                    except Exception:
                        pass
                    update_task(db, task, status="failed", error=str(e), retry_count=attempt)
                    push_progress(task_id, -1, "failed", error=str(e))
                    _audit_worker(_task_uname, "task_text_error",
                                  f"文本翻译失败：{str(e)[:200]}", status="error")
                    raise e
    finally:
        _pause_monitor_stop.set()  # 停止后台暂停监控线程
        cleanup_cancel_event(task_id)
        try:
            from routes.translate_routes import _dec_user_concurrency
            _dec_user_concurrency(task.user_id)
        except Exception:
            pass



@celery_app.task(base=DatabaseTask, bind=True, max_retries=3, default_retry_delay=60)
def translate_document_task(self, file_id, target_lang, source_lang, task_id, filename=None, trace_id=""):
    set_trace_id(trace_id)
    db = self.db

    logger.info(f"[文档翻译] task_id={task_id} trace={trace_id} 开始 file_id={file_id} (重试 {self.request.retries}/{self.max_retries})")

    task = db.query(TaskModel).filter(TaskModel.id == task_id).first()
    if not task:
        logger.error(f"Task {task_id} 不存在")
        return  # 不重试：task 不存在则放弃
    if task.status == "cancelled":
        logger.info(f"[文档翻译] task_id={task_id} 已取消，跳过执行")
        return

    _task_uname = _task_username(db, task)
    _audit_worker(_task_uname, "task_doc_start",
                  f"开始翻译文档：{filename or file_id}")

    ext = os.path.splitext(file_id)[1].lower()
    tmp_input = f"{TEMP_DIR}/{uuid.uuid4()}{ext}"
    tmp_output = f"{TEMP_DIR}/{uuid.uuid4()}{ext}"

    cancel_evt = get_cancel_event(task_id)
    _pause_monitor_stop = _start_pause_monitor(task_id, cancel_evt)
    is_retrying = False  # 标记：finally 中据此决定是否清理

    def check_paused():
        """阻塞直到任务状态不再是 paused，或超时 30 分钟。

        仅在任务确实为 paused 时才中断 Ollama 请求，避免无条件打断正常翻译。
        """
        # 先检查是否真的暂停了 — 没暂停直接返回，不打断任何东西
        try:
            db.refresh(task)
        except Exception:
            pass
        if task.status != "paused":
            return

        # 确认暂停，中断当前 Ollama 请求
        cancel_evt.set()
        logger.info(f"[文档翻译] task_id={task_id} 已暂停，等待恢复...")
        waited = 0
        while True:
            time.sleep(5)
            waited += 5
            try:
                db.refresh(task)
            except Exception:
                pass
            logger.debug(f"[文档翻译] task_id={task_id} 当前状态={task.status} 等待={waited}s")
            if task.status != "paused":
                logger.info(f"[文档翻译] task_id={task_id} 状态变更为 {task.status}，继续翻译")
                if not is_cancel_requested(task_id):
                    cancel_evt.clear()
                return
            if waited >= 1800:
                raise Exception("任务暂停超时（30分钟）")

    try:
        update_task(db, task, status="running", progress=10)
        push_progress(task_id, 10, "running")

        download_file(file_id, tmp_input)
        if not os.path.exists(tmp_input):
            raise Exception("文件下载失败")

        if not filename:
            basename = os.path.basename(file_id)
            name_without_uuid = re.sub(r'^[0-9a-f-]{36}', '', basename)
            if name_without_uuid:
                filename = f"translated_{name_without_uuid}"
            else:
                filename = f"translated{ext}"

        # 进度回调：文档处理器内部报告详细进度
        # done/total 现在是字符数（加权），百分比更准确反映实际翻译量
        def on_progress(done_chars, total_chars, label=""):
            if total_chars > 0:
                pct = min(10 + int(90 * done_chars / total_chars), 99)
                update_task(db, task, status="running", progress=pct)
                push_progress(task_id, pct, "running", detail=label)

        def _on_stage(stage):
            """阶段切换回调：推送进度 + 记录"进行中"审计日志。"""
            push_progress(task_id, task.progress or 10, "running", detail=f"{stage}", stage=stage)
            _stage_cn = {"parsing": "解析文档", "extracting": "提取内容", "translating": "翻译内容",
                         "restoring": "还原格式", "validating": "校验结果", "queued": "排队等待"}.get(stage, stage)
            _audit_worker(_task_uname, "task_doc_stage", f"翻译进行中：{filename or ''}｜{_stage_cn}")

        if ext == ".txt":
            logger.info("处理 TXT 文件")
            try:
                process_txt_task(tmp_input, tmp_output, target_lang,
                                 cancel_event=cancel_evt, pause_check=check_paused,
                                 user_id=task.user_id, progress_callback=on_progress)
            except Exception as e:
                logger.exception(f"TXT翻译失败: {e}")
                raise Exception(f"TXT文件翻译失败: {e}")

        elif ext == ".docx":
            logger.info("处理 docx 文件")
            translate_docx(tmp_input, tmp_output, source_lang, target_lang, check_paused, on_progress, cancel_event=cancel_evt, user_id=task.user_id, task_id=task_id, on_stage=_on_stage)

        elif ext == ".pptx":
            logger.info("处理 pptx 文件")
            translate_pptx(tmp_input, tmp_output, source_lang, target_lang, check_paused, on_progress, cancel_event=cancel_evt, user_id=task.user_id, task_id=task_id, on_stage=_on_stage)

        elif ext in [".xlsx", ".xlsm"]:
            logger.info("处理 xlsx 文件")
            translate_excel(tmp_input, tmp_output, source_lang, target_lang, check_paused, on_progress, cancel_event=cancel_evt, user_id=task.user_id, task_id=task_id, on_stage=_on_stage)

        elif ext == ".pdf":
            logger.info("处理 PDF 文件")
            from document_processors.pdf_processor import translate_pdf
            from services.translator import translate as _t
            translate_pdf(tmp_input, tmp_output,
                          lambda t, tl: _t(t, tl, source_lang),
                          target_lang, source_lang,
                          on_progress=on_progress)

        else:
            raise Exception(f"不支持的文件格式: {ext}")

        if not os.path.exists(tmp_output):
            raise Exception("输出文件生成失败")

        if is_cancel_requested(task_id) or task.status == "cancelled":
            update_task(db, task, status="cancelled", error="任务已取消")
            push_progress(task_id, task.progress or 0, "cancelled", error="任务已取消")
            _audit_worker(_task_uname, "task_doc_cancelled", f"文档翻译已取消：{filename or ''}")
            return

        output_file_id = f"output/{uuid.uuid4()}{ext}"
        upload_file(tmp_output, output_file_id)

        # P2-7: 原子标记 done（仅当未取消）；若已被取消则清理刚上传的结果，不置 done
        if not _atomic_mark_done(db, task_id, status="done", progress=100, result=output_file_id):
            try:
                from services.storage import delete_file
                delete_file(output_file_id)
            except Exception:
                pass
            push_progress(task_id, task.progress or 0, "cancelled", error="任务已取消")
            _audit_worker(_task_uname, "task_doc_cancelled", f"文档翻译已取消：{filename or ''}")
            return
        push_progress(task_id, 100, "done", result=output_file_id)

        logger.info(f"[文档翻译] task_id={task_id} 完成")
        _audit_worker(_task_uname, "task_doc_done", f"文档翻译完成：{filename or ''}")
        # 翻译完成后投递术语校准（默认关闭；设 ENABLE_TERM_CALIBRATION=1 且算力足够时启用）
        if os.getenv("ENABLE_TERM_CALIBRATION", "0") == "1":
            try:
                celery_app.send_task('tasks.term_tasks.calibrate_terms_task', countdown=120)
            except Exception as _e:
                logger.debug(f"[术语校准] 投递失败: {_e}")

    except Exception as e:
        logger.exception(f"[文档翻译] task_id={task_id} 失败 (尝试 {self.request.retries + 1}/{self.max_retries + 1})")
        try:
            db.rollback()
        except Exception:
            pass

        if is_cancel_requested(task_id) or task.status == "cancelled":
            update_task(db, task, status="cancelled", error="任务已取消")
            push_progress(task_id, task.progress or 0, "cancelled", error="任务已取消")
            return

        # 还有重试次数 → Celery 自动重试
        if self.request.retries < self.max_retries:
            update_task(db, task, status="queued", progress=task.progress or 0,
                        error=f"失败重试中 ({self.request.retries + 1}/{self.max_retries + 1}): {str(e)[:200]}")
            push_progress(task_id, task.progress or 0, "queued",
                          detail=f"失败重试中 ({self.request.retries + 1}/{self.max_retries + 1})")
            is_retrying = True
            # 递增 retry_count 后才 retry
            try:
                task.retry_count = (task.retry_count or 0) + 1
                db.commit()
            except Exception:
                pass
            raise self.retry(exc=e, countdown=60 * (2 ** self.request.retries))

        # 重试耗尽 → 最终失败
        update_task(db, task, status="failed", error=str(e))
        push_progress(task_id, -1, "failed", error=str(e))
        _audit_worker(_task_uname, "task_doc_error",
                      f"文档翻译失败：{filename or ''}｜{str(e)[:200]}",
                      status="error")
        raise e

    finally:
        _pause_monitor_stop.set()
        cleanup_cancel_event(task_id)
        # 重试中不递减并发、不删断点（任务尚未结束）
        if not is_retrying:
            try:
                from routes.admin_routes import decr_concurrency_active
                decr_concurrency_active()
            except Exception:
                pass
            try:
                from services.checkpoint import delete_checkpoint
                delete_checkpoint(task_id)
            except Exception:
                pass
        try:
            from routes.translate_routes import _dec_user_concurrency
            _dec_user_concurrency(task.user_id)
        except Exception:
            pass
        try:
            if os.path.exists(tmp_input):
                os.remove(tmp_input)
            if os.path.exists(tmp_output):
                os.remove(tmp_output)
        except Exception as e:
            logger.warning(f"清理临时文件失败: {e}")

@celery_app.task
def cleanup_temp_files():
    """清理超过 24 小时的临时文件（P2-6：保护活动任务文件 + 严格目录边界 + fail-safe）"""
    import glob as glob_module
    from database import SessionLocal
    from models import Task

    temp_dir = TEMP_DIR
    temp_dir_real = os.path.realpath(temp_dir)
    max_age = 86400  # 24 小时
    now = time.time()
    cleaned = 0
    skipped_active = 0

    # 收集活动任务 id：进行中/排队任务的文件与分片必须保留
    active_ids = set()
    try:
        db = SessionLocal()
        for (tid,) in db.query(Task.id).filter(
            Task.status.in_(["pending", "queued", "running", "paused", "retrying"])
        ).all():
            active_ids.add(str(tid))
        db.close()
    except Exception as e:
        # fail-safe：查不到活动任务就放弃本轮清理，避免误删
        logger.warning(f"清理: 查询活动任务失败，跳过本轮清理: {e}")
        return 0

    def _in_temp(p):
        try:
            return os.path.commonpath([os.path.realpath(p), temp_dir_real]) == temp_dir_real
        except ValueError:
            return False

    def _is_active(p):
        base = os.path.basename(p)
        return any(aid in base for aid in active_ids)

    def _safe_clean(p, allow_dir=False):
        nonlocal cleaned, skipped_active
        if not _in_temp(p):
            return
        if _is_active(p):
            skipped_active += 1
            return
        try:
            if now - os.path.getmtime(p) <= max_age:
                return
            if os.path.isdir(p):
                if allow_dir:
                    shutil.rmtree(p)
                    cleaned += 1
            else:
                os.remove(p)
                cleaned += 1
        except FileNotFoundError:
            pass
        except Exception as e:
            logger.warning(f"清理失败 {p}: {e}")

    # 文档临时文件
    for pattern in ["*.docx", "*.pptx", "*.xlsx", "*.xlsm", "*.txt", "download_*"]:
        for fp in glob_module.glob(os.path.join(temp_dir, pattern)):
            if os.path.isfile(fp):
                _safe_clean(fp)

    # 分片残留（uuid_索引格式）
    for fp in glob_module.glob(os.path.join(temp_dir, "*_*")):
        if os.path.isfile(fp) and re.fullmatch(r"[0-9a-fA-F-]{36}_[0-9]+", os.path.basename(fp)):
            _safe_clean(fp)

    # chunks 临时目录
    chunks_dir = os.path.join(temp_dir, "chunks")
    if os.path.isdir(chunks_dir) and _in_temp(chunks_dir):
        for item in os.listdir(chunks_dir):
            _safe_clean(os.path.join(chunks_dir, item), allow_dir=True)

    logger.info(f"定时清理完成：清理 {cleaned} 个，跳过活动任务文件 {skipped_active} 个")
    return cleaned
