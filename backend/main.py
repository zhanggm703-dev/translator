# Organization: zhanggaoming
"""
翻译平台入口 — FastAPI 应用
"""
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from loguru import logger

from app.logging_config import setup_logging
from app.trace import set_trace_id, trace_context
from app.metrics_middleware import metrics_middleware
from config import ADMIN_USERNAME, ADMIN_PASSWORD
from database import init_db, SessionLocal
from models import User
from auth import hash_password
from exceptions import AppException

# ── 日志 ──
setup_logging()

# 最大请求体 100MB（文档上传）
MAX_REQUEST_BODY = 100 * 1024 * 1024


# ── 生命周期 ──
@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动初始化 + 优雅关闭"""
    logger.info("正在初始化数据库...")
    init_db()
    _ensure_admin_user()
    _maybe_clear_cache()
    # 启动后台指标采集器
    from app.metrics_collector import start_collector
    start_collector()
    logger.info("服务启动完成")
    yield
    logger.info("服务关闭")


def _maybe_clear_cache():
    """根据环境变量 CLEAR_CACHE_ON_START 清理 Redis 翻译缓存和数据库脏记忆。

    部署含修复的版本时设置 CLEAR_CACHE_ON_START=true，启动后自动清理一次。
    清理完成后可移除该环境变量。
    """
    import os
    if os.getenv("CLEAR_CACHE_ON_START", "").lower() not in ("true", "1", "yes"):
        return

    logger.warning("CLEAR_CACHE_ON_START=true，开始清理翻译缓存...")

    # 1. 清理 Redis 翻译缓存 (db=1)
    try:
        from services.cache import _get_redis
        r = _get_redis()
        if r:
            keys = r.keys("transcache:*")
            if keys:
                r.delete(*keys)
                logger.info(f"已清理 {len(keys)} 条 Redis 翻译缓存")
            else:
                logger.info("Redis 翻译缓存为空，无需清理")
    except Exception as e:
        logger.warning(f"Redis 缓存清理失败: {e}")

    # 2. 清理数据库中的脏翻译记忆（输出长度异常短或语言不匹配）
    try:
        from models import TranslationMemory
        import re
        db = SessionLocal()
        dirty_ids = []
        memories = db.query(TranslationMemory).all()
        for m in memories:
            src_len = len(m.source_text or "")
            tgt_len = len(m.target_text or "")
            # 长度异常：输出 < 输入的 20%
            if src_len > 10 and tgt_len < src_len * 0.20:
                dirty_ids.append(m.id)
                continue
            # 日文目标无假名
            if m.target_lang and m.target_lang.lower() in ("japanese", "日文", "日语", "日本語"):
                has_kana = bool(re.search(r"[\u3040-\u309f\u30a0-\u30ff]", m.target_text or ""))
                has_han = bool(re.search(r"[\u4e00-\u9fff]", m.target_text or ""))
                if not has_kana and has_han and tgt_len > 5 and src_len > 10 and tgt_len < src_len * 0.3:
                    dirty_ids.append(m.id)

        if dirty_ids:
            db.query(TranslationMemory).filter(TranslationMemory.id.in_(dirty_ids)).delete(synchronize_session=False)
            db.commit()
            logger.warning(f"已清理 {len(dirty_ids)} 条脏翻译记忆: ids={dirty_ids}")
        else:
            logger.info("数据库翻译记忆正常，无需清理")
        db.close()
    except Exception as e:
        logger.warning(f"数据库脏记忆清理失败: {e}")


def _ensure_admin_user():
    """确保 admin 用户存在"""
    db = SessionLocal()
    try:
        admin = db.query(User).filter(User.username == ADMIN_USERNAME).first()
        if not admin:
            admin = User(
                username=ADMIN_USERNAME,
                password_hash=hash_password(ADMIN_PASSWORD),
                role="admin",
            )
            db.add(admin)
            db.commit()
            logger.info(f"已创建管理员账户: {ADMIN_USERNAME}")
    finally:
        db.close()


# ── App ──
app = FastAPI(
    title="Translator API",
    version="2.0",
    lifespan=lifespan,
)

# ── Middleware Stack（顺序重要：外→内） ──
# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# GZip 压缩
app.add_middleware(GZipMiddleware, minimum_size=1024)

# 请求体大小限制
@app.middleware("http")
async def body_size_limit(request: Request, call_next):
    content_length = request.headers.get("content-length")
    try:
        content_length_value = int(content_length) if content_length else 0
    except (TypeError, ValueError):
        return JSONResponse(status_code=400, content={"detail": "Content-Length 无效"})
    if content_length_value > MAX_REQUEST_BODY:
        return JSONResponse(
            status_code=413,
            content={"detail": f"请求体过大，最大 {MAX_REQUEST_BODY // 1024 // 1024}MB"},
        )
    return await call_next(request)


# 限流（令牌桶，按客户端真实 IP；需 uvicorn --proxy-headers 才能取到转发链真实 IP）
from rate_limit import rate_limit_middleware
from fastapi import HTTPException as _HTTPException


@app.middleware("http")
async def rate_limit_mw(request: Request, call_next):
    try:
        rate_limit_middleware(request)
    except _HTTPException as e:
        return JSONResponse(status_code=e.status_code, content={"detail": e.detail})
    return await call_next(request)


# 指标中间件
app.middleware("http")(metrics_middleware)


# Trace ID 中间件
@app.middleware("http")
async def trace_middleware(request: Request, call_next):
    tid = request.headers.get("X-Trace-ID", "")
    with trace_context(tid) as trace_id:
        try:
            response = await call_next(request)
        except Exception:
            logger.exception(f"未处理异常 trace={trace_id} path={request.url.path}")
            return JSONResponse(status_code=500, content={"detail": "服务器内部错误"})
        response.headers["X-Trace-ID"] = trace_id
        return response


# ── 全局异常处理 ──
@app.exception_handler(AppException)
async def app_exception_handler(request: Request, exc: AppException):
    logger.warning(f"AppException: {exc.status_code} {exc.detail} path={request.url.path}")
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


# ── Prometheus /metrics 端点 ──
@app.get("/metrics")
def prometheus_metrics():
    from app.prometheus_metrics import metrics_endpoint
    from fastapi.responses import Response
    return Response(content=metrics_endpoint(), media_type="text/plain")


# ── 注册路由 ──
from routes.auth_routes import router as auth_router
from routes.translate_routes import router as translate_router
from routes.memory_routes import router as memory_router
from routes.admin_routes import router as admin_router

app.include_router(auth_router)
app.include_router(translate_router)
app.include_router(memory_router)
app.include_router(admin_router)
