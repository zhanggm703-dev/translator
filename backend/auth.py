# Organization: zhanggaoming
"""
认证模块 — JWT token 签发 / 校验 + 密码哈希
"""
import uuid
from datetime import datetime, timedelta
from typing import Optional
from jose import JWTError, jwt
from passlib.context import CryptContext
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from loguru import logger

from config import JWT_SECRET, JWT_ALGORITHM, JWT_EXPIRATION_HOURS
from database import SessionLocal
from models import User

# =========================
# 密码哈希
# =========================
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
security = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


# =========================
# JWT
# =========================
def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    now = datetime.utcnow()
    expire = now + (expires_delta or timedelta(hours=JWT_EXPIRATION_HOURS))
    to_encode.update({
        "exp": expire,
        "iat": now,
        "jti": str(uuid.uuid4()),
    })
    return jwt.encode(to_encode, JWT_SECRET, algorithm=JWT_ALGORITHM)


def decode_token(token: str) -> Optional[dict]:
    try:
        return jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    except JWTError as e:
        logger.debug(f"Token 解析失败: {type(e).__name__}")
        return None


# =========================
# Token 撤销（C6：登出使 jti 失效）
# =========================
def _revoke_store():
    """Redis 客户端（撤销列表）；不可用返回 None。"""
    try:
        import redis
        from config import REDIS_URL
        return redis.from_url(REDIS_URL, socket_connect_timeout=1, socket_timeout=1)
    except Exception:
        return None


def revoke_token(payload: dict, db) -> None:
    """P1-2: 撤销记录写入 SQLite（持久、不被 Redis LRU 驱逐、与 Celery 分离）。"""
    jti = payload.get("jti")
    if not jti:
        return
    from datetime import datetime as _dt
    from models import RevokedToken
    exp = payload.get("exp")
    exp_dt = _dt.utcfromtimestamp(exp) if exp else (_dt.utcnow() + timedelta(hours=JWT_EXPIRATION_HOURS))
    try:
        if not db.query(RevokedToken).filter(RevokedToken.jti == jti).first():
            db.add(RevokedToken(jti=jti, expires_at=exp_dt))
            db.commit()
    except Exception as e:
        db.rollback()
        logger.error(f"撤销写入失败: {e}")
        raise HTTPException(status_code=503, detail="登出服务暂不可用")


def _is_token_revoked(jti: str, db) -> bool:
    """P1-2: 查询 SQLite 撤销表。异常时 fail-closed（拒绝，禁止静默跳过）。"""
    from datetime import datetime as _dt
    from models import RevokedToken
    try:
        return db.query(RevokedToken).filter(
            RevokedToken.jti == jti,
            RevokedToken.expires_at > _dt.utcnow(),
        ).first() is not None
    except Exception as e:
        logger.error(f"撤销检查失败 — fail-closed: {e}")
        raise HTTPException(status_code=503, detail="认证服务暂不可用")


# =========================
# 依赖注入
# =========================
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    db: Session = Depends(get_db),
) -> Optional[User]:
    """从 Authorization Bearer header 解析当前用户（C5：不接受 URL ?token= 认证）。"""
    token = credentials.credentials if credentials else None
    if not token:
        return None
    payload = decode_token(token)
    if payload is None:
        logger.debug("Token 无效或已过期")
        return None
    # C6/P1-2: 检查 token 是否已被登出撤销（jti 黑名单，SQLite）
    jti = payload.get("jti")
    if jti and _is_token_revoked(jti, db):
        logger.debug(f"Token 已被撤销 jti={jti}")
        return None
    user_id = payload.get("sub")
    if user_id is None:
        logger.debug("Token payload 缺少 sub")
        return None
    try:
        uid = int(user_id)
    except (ValueError, TypeError):
        logger.warning(f"无效的 user_id: {user_id}")
        return None
    user = db.query(User).filter(User.id == uid).first()
    if user is None:
        logger.warning(f"用户不存在: user_id={uid}")
    return user


def require_user(current_user: Optional[User] = Depends(get_current_user)):
    """强制认证 — 未登录返回 401"""
    if current_user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="未登录或 token 已过期")
    return current_user


def require_admin(current_user: User = Depends(require_user)):
    """强制管理员权限"""
    if current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="需要管理员权限")
    return current_user
