# Organization: zhanggaoming
"""术语校准的 Celery 周期任务（由 beat 定时投递，空闲期执行）。"""
from tasks.celery_app import celery_app
from tasks.worker import DatabaseTask
from loguru import logger


@celery_app.task(base=DatabaseTask, bind=True)
def calibrate_terms_task(self):
    """空闲期自动校准术语库：补充候选 + 校验已有术语。"""
    from services.term_calibration import run_calibration
    db = self.db
    try:
        result = run_calibration(db)
        logger.info(f"[术语校准] 周期任务完成: {result}")
        return result
    except Exception:
        logger.exception("[术语校准] 周期任务异常")
        raise
