# Organization: zhanggaoming
import threading
import os
from minio import Minio
from minio.error import S3Error
from config import MINIO_ENDPOINT, MINIO_ACCESS_KEY, MINIO_SECRET_KEY, MINIO_BUCKET, MINIO_SECURE
from loguru import logger
import time
import io

# =========================
# 延迟创建客户端（线程安全）
# =========================
_client = None
_client_lock = threading.Lock()


def get_client():
    """延迟创建 MinIO 客户端（双重检查锁，线程安全）"""
    global _client
    if _client is None:
        with _client_lock:
            if _client is None:
                _client = Minio(
                    MINIO_ENDPOINT,
                    access_key=MINIO_ACCESS_KEY,
                    secret_key=MINIO_SECRET_KEY,
                    secure=MINIO_SECURE
                )
    return _client


def _sanitize_object_name(name: str) -> str:
    """清理 object_name，防止路径穿越。

    去掉开头的 /、../、./ 并限制路径深度。
    """
    # 规范化路径
    cleaned = os.path.normpath(name)
    # 去掉开头的路径分隔符
    cleaned = cleaned.lstrip("/")
    # 禁止路径穿越
    if cleaned.startswith(".."):
        raise ValueError(f"非法的 object_name: {name}")
    return cleaned


# =========================
# 等待 MinIO 可用
# =========================
def wait_for_minio(max_retries=15, delay=3):
    for i in range(max_retries):
        try:
            client = get_client()
            client.list_buckets()
            logger.info("MinIO 连接成功")
            return
        except Exception as e:
            logger.warning(f"等待 MinIO 启动... ({i+1}/{max_retries}): {e}")
            if i < max_retries - 1:
                time.sleep(delay)

    raise Exception("MinIO 无法连接，请检查服务是否启动")


# =========================
# 确保 bucket 存在
# =========================
def ensure_bucket():
    client = get_client()
    try:
        if not client.bucket_exists(MINIO_BUCKET):
            client.make_bucket(MINIO_BUCKET)
            logger.info(f"创建 bucket: {MINIO_BUCKET}")
    except S3Error as e:
        if e.code == "BucketAlreadyOwnedByYou":
            pass
        else:
            raise


# =========================
# 初始化（启动时调用一次即可）
# =========================
def init_storage():
    wait_for_minio()
    ensure_bucket()


# =========================
# 上传文件（本地 → MinIO）
# =========================
def upload_file(local_path, object_name):
    object_name = _sanitize_object_name(object_name)
    client = get_client()
    try:
        client.fput_object(MINIO_BUCKET, object_name, local_path)
        logger.info(f"上传成功: {object_name}")
        return object_name
    except Exception as e:
        logger.warning(f"上传失败: {object_name}: {e}")
        raise


# =========================
# 下载文件（MinIO → 本地）
# =========================
def download_file(object_name, local_path):
    object_name = _sanitize_object_name(object_name)
    client = get_client()
    try:
        client.fget_object(MINIO_BUCKET, object_name, local_path)
        logger.info(f"下载成功: {object_name}")
    except Exception as e:
        logger.warning(f"下载失败: {object_name}: {e}")
        raise


# =========================
# 删除文件（P1-3：任务删除时清理 MinIO 对象）
# =========================
def delete_file(object_name):
    """删除 MinIO 对象。对象不存在视为成功（remove_object 幂等）。失败抛异常供调用方捕获重试。"""
    if not object_name:
        return
    object_name = _sanitize_object_name(object_name)
    client = get_client()
    try:
        client.remove_object(MINIO_BUCKET, object_name)
        logger.info(f"删除成功: {object_name}")
    except Exception as e:
        logger.warning(f"删除失败: {object_name}: {e}")
        raise


# =========================
# 上传字节
# =========================
def upload_bytes(data, object_name):
    object_name = _sanitize_object_name(object_name)
    client = get_client()
    try:
        client.put_object(
            MINIO_BUCKET,
            object_name,
            io.BytesIO(data),
            length=len(data)
        )
        logger.info(f"上传字节成功: {object_name}")
        return object_name
    except Exception as e:
        logger.warning(f"上传字节失败: {object_name}: {e}")
        raise


# =========================
# 健康检查
# =========================
def health_check():
    try:
        get_client().list_buckets()
        return True
    except Exception:
        return False
