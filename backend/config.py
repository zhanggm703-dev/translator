# Organization: zhanggaoming
"""
全局配置 — 统一从环境变量读取，启动时做合法性校验
"""
import os
import sys
from pathlib import Path
from loguru import logger

# =========================
# 数据库
# =========================
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
BASE_DIR = Path(__file__).resolve().parent
CHECKPOINT_DIR = os.getenv("CHECKPOINT_DIR", str(BASE_DIR / "data" / "checkpoints"))

# =========================
# 运行环境（决定安全校验强度）
# =========================
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()
IS_PRODUCTION = ENVIRONMENT in ("production", "prod")

# =========================
# 临时文件目录
# =========================
TEMP_DIR = os.getenv("TEMP_DIR", str(BASE_DIR / "data" / "temp"))
os.makedirs(TEMP_DIR, exist_ok=True)


def _require_env(name: str, default: str = None) -> str:
    """读取环境变量，无默认值时缺失则报错退出。"""
    val = os.getenv(name, default)
    if val is None or val == "":
        logger.error(f"必须设置环境变量: {name}")
        sys.exit(1)
    return val


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (ValueError, TypeError):
        logger.error(f"环境变量 {name} 必须是整数，当前值: {os.getenv(name)}")
        sys.exit(1)


def _env_bool(name: str, default: bool) -> bool:
    val = os.getenv(name, str(default)).lower()
    if val in ("true", "1", "yes", "on"):
        return True
    if val in ("false", "0", "no", "off"):
        return False
    logger.error(f"环境变量 {name} 必须是布尔值，当前值: {os.getenv(name)}")
    sys.exit(1)


# =========================
# 文档上传限制
# =========================
MAX_DOCUMENT_SIZE_MB = _env_int("MAX_DOCUMENT_SIZE_MB", 50)
MAX_DOCUMENT_SIZE_BYTES = MAX_DOCUMENT_SIZE_MB * 1024 * 1024
MAX_CHUNK_SIZE_MB = _env_int("MAX_CHUNK_SIZE_MB", 5)
MAX_CHUNK_SIZE_BYTES = MAX_CHUNK_SIZE_MB * 1024 * 1024
MAX_DOCUMENT_CHUNKS = max(1, (MAX_DOCUMENT_SIZE_BYTES + MAX_CHUNK_SIZE_BYTES - 1) // MAX_CHUNK_SIZE_BYTES)
SUPPORTED_DOCUMENT_EXTENSIONS = (".txt", ".docx", ".xlsx", ".xlsm", ".pptx")

# =========================
# Redis
# =========================
REDIS_HOST = os.getenv("REDIS_HOST", "redis")
REDIS_PORT = _env_int("REDIS_PORT", 6379)
REDIS_URL = f"redis://{REDIS_HOST}:{REDIS_PORT}/0"

# =========================
# JWT
# =========================
_DEFAULT_JWT_SECRETS = {"change-me-in-production-please", "translator-secret-key-change-me", ""}
JWT_SECRET = _require_env("JWT_SECRET", "change-me-in-production-please")
if IS_PRODUCTION and (JWT_SECRET in _DEFAULT_JWT_SECRETS or len(JWT_SECRET) < 32):
    logger.error(
        "生产环境(ENVIRONMENT=production)禁止使用默认或过短(<32字符)的 JWT_SECRET，"
        "请通过环境变量 JWT_SECRET 设置强随机密钥后再启动"
    )
    sys.exit(1)
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
JWT_EXPIRATION_HOURS = _env_int("JWT_EXPIRATION_HOURS", 24)

# =========================
# 管理员
# =========================
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "Admin@123")
if IS_PRODUCTION and ADMIN_PASSWORD in ("Admin@123", "admin", "password", ""):
    logger.error("生产环境禁止使用默认管理员密码，请通过环境变量 ADMIN_PASSWORD 设置强密码后再启动")
    sys.exit(1)

# =========================
# MinIO
# =========================
MINIO_ENDPOINT = os.getenv("MINIO_ENDPOINT", "minio:9000")
MINIO_ACCESS_KEY = os.getenv("MINIO_ACCESS_KEY", "minioadmin")
MINIO_SECRET_KEY = os.getenv("MINIO_SECRET_KEY", "minioadmin")
MINIO_BUCKET = os.getenv("MINIO_BUCKET", "translator")
MINIO_SECURE = _env_bool("MINIO_SECURE", False)

# =========================
# 翻译引擎
# =========================
TRANSLATE_ENGINE = os.getenv("TRANSLATE_ENGINE", "ollama")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://ollama:11434/api/chat")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "translategemma:27b")
OLLAMA_TIMEOUT = _env_int("OLLAMA_TIMEOUT", 600)
MODEL = os.getenv("MODEL", OLLAMA_MODEL)  # 兼容旧变量名
VLLM_URL = os.getenv("VLLM_URL", "http://vllm:8000/v1/chat/completions")
VLLM_MODEL = os.getenv("VLLM_MODEL", "")
VLLM_API_KEY = os.getenv("VLLM_API_KEY", "EMPTY")
VLLM_TIMEOUT = _env_int("VLLM_TIMEOUT", 600)
ENGINE_CONFIG_FILE = os.getenv("ENGINE_CONFIG_FILE", str(BASE_DIR / "data" / ".engine_config"))

# =========================
# 翻译参数
# =========================
MAX_TRANSLATE_RETRIES = _env_int("MAX_TRANSLATE_RETRIES", 2)
RETRY_BACKOFF_BASE = _env_int("RETRY_BACKOFF_BASE", 5)
BATCH_SIZE = _env_int("BATCH_SIZE", 16)

# =========================
# Celery
# =========================
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", REDIS_URL)
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", REDIS_URL)

# =========================
# 日志
# =========================
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

# =========================
# 启动校验（仅校验关键安全项）
# =========================
_warnings = []

if not IS_PRODUCTION and JWT_SECRET in _DEFAULT_JWT_SECRETS:
    _warnings.append("JWT_SECRET 使用默认值（开发环境），生产环境请设置 ENVIRONMENT=production 并覆盖 JWT_SECRET")

if ADMIN_PASSWORD in ("Admin@123", "admin", "password"):
    _warnings.append("ADMIN_PASSWORD 使用弱密码，生产环境请通过环境变量覆盖")

if MINIO_ACCESS_KEY == "minioadmin" and MINIO_SECRET_KEY == "minioadmin":
    _warnings.append("MinIO 使用默认凭证，生产环境请通过环境变量覆盖")

if TRANSLATE_ENGINE not in ("ollama", "vllm"):
    logger.error(f"不支持的翻译引擎: {TRANSLATE_ENGINE}，仅支持 ollama/vllm")
    sys.exit(1)

for w in _warnings:
    logger.warning(f"[配置警告] {w}")
