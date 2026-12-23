# Organization: zhanggaoming
"""翻译进度断点 — 支持文档翻译中断后从上次位置继续"""
import json
import os
from loguru import logger
from config import CHECKPOINT_DIR


def save_checkpoint(task_id: str, done_results: dict, total_count: int) -> None:
    """保存已完成的翻译结果。SIGKILL 后下次启动可从此恢复。"""
    os.makedirs(CHECKPOINT_DIR, exist_ok=True)
    path = os.path.join(CHECKPOINT_DIR, f"{task_id}.json")
    payload = {"done_results": done_results, "total_count": total_count}
    # 先写临时文件再原子 rename，防止 SIGKILL 时写入一半
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp_path, path)


def load_checkpoint(task_id: str) -> dict | None:
    """加载断点。返回 None 表示无断点（全新任务）。"""
    path = os.path.join(CHECKPOINT_DIR, f"{task_id}.json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if data.get("done_results"):
            logger.info(f"[断点续跑] task={task_id} 恢复 {len(data['done_results'])}/{data.get('total_count', '?')} 条已翻译")
        return data
    except (json.JSONDecodeError, KeyError) as e:
        logger.warning(f"[断点续跑] task={task_id} 断点文件损坏: {e}")
        return None


def delete_checkpoint(task_id: str) -> None:
    """任务完成后清理断点文件。"""
    path = os.path.join(CHECKPOINT_DIR, f"{task_id}.json")
    if os.path.exists(path):
        os.remove(path)
        logger.debug(f"[断点续跑] task={task_id} 断点已清理")
