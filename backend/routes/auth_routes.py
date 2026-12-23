# Organization: zhanggaoming
"""
认证路由 — 登录 / 登出 / 个人信息 / 密码修改
"""
from fastapi import APIRouter, Depends, HTTPException, status, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from loguru import logger

from auth import (
    hash_password, verify_password, create_access_token,
    get_db, require_user,
)
from models import User
from datetime_utils import isoformat_utc

router = APIRouter(prefix="/api/auth", tags=["auth"])


# =========================
# Schemas
# =========================
class LoginRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class PasswordChangeRequest(BaseModel):
    old_password: str = Field(default="", min_length=1)
    new_password: str = Field(default="", min_length=6, max_length=128)


class UserInfo(BaseModel):
    id: int
    username: str
    role: str
    is_active: bool

    class Config:
        from_attributes = True


# =========================
# 登录
# =========================
# 登录防爆破：同一用户名连续失败 5 次锁定 5 分钟（Redis 计数；不可用时降级放行）
_LOGIN_MAX_FAILS = 5
_LOGIN_FAIL_WINDOW = 300


def _fail_store():
    """返回 redis 客户端；不可用返回 None（降级不阻断登录）。"""
    try:
        import redis as _redis
        from config import REDIS_URL
        return _redis.from_url(REDIS_URL, socket_connect_timeout=1, socket_timeout=1)
    except Exception:
        return None


@router.post("/login")
def login(request: Request, req: LoginRequest, db: Session = Depends(get_db)):
    fail_key = f"login_fail:{req.username}"
    store = _fail_store()
    if store is not None:
        try:
            if int(store.get(fail_key) or 0) >= _LOGIN_MAX_FAILS:
                ttl = store.ttl(fail_key)
                raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                                    detail=f"登录失败次数过多，请等待 {max(ttl, 1)} 秒后再试")
        except HTTPException:
            raise
        except Exception:
            store = None
    user = db.query(User).filter(User.username == req.username).first()
    if not user or not verify_password(req.password, user.password_hash):
        if store is not None:
            try:
                store.incr(fail_key)
                store.expire(fail_key, _LOGIN_FAIL_WINDOW)
            except Exception:
                pass
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="用户名或密码错误")
    # 登录成功：清除失败计数
    if store is not None:
        try:
            store.delete(fail_key)
        except Exception:
            pass
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="账户已被禁用")

    token = create_access_token({"sub": str(user.id), "role": user.role})
    logger.info(f"用户登录: {user.username}")
    # 记录最后登录时间 + IP
    from datetime import datetime as _dt
    user.last_login = _dt.utcnow()
    try:
        # uvicorn 已启用 --proxy-headers，request.client.host 为真实客户端 IP
        user.last_login_ip = request.client.host if request.client else None
    except Exception:
        pass
    db.commit()
    # 记录登录日志
    try:
        from routes.admin_routes import _add_log
        _add_log("login", user.username, f"{'管理员' if user.role == 'admin' else '用户'}登录")
    except Exception:
        pass
    return {
        "token": token,
        "token_type": "bearer",
        "user": {"id": user.id, "username": user.username, "role": user.role},
    }


# =========================
# 登出（C6：真正撤销当前 token）
# =========================
@router.post("/logout")
def logout(request: Request, db: Session = Depends(get_db)):
    from auth import decode_token, revoke_token
    authz = request.headers.get("authorization", "")
    if authz.lower().startswith("bearer "):
        payload = decode_token(authz[7:].strip())
        if payload:
            revoke_token(payload, db)
    return {"message": "已登出"}
@router.get("/me")
def get_me(current_user: User = Depends(require_user)):
    return {
        "id": current_user.id,
        "username": current_user.username,
        "email": "",
        "role": current_user.role,
        "status": "active" if current_user.is_active else "disabled",
        "is_active": current_user.is_active,
        "created_at": isoformat_utc(current_user.created_at),
    }


# =========================
# 修改个人信息
# =========================
class UpdateMeRequest(BaseModel):
    username: str = Field(default="", min_length=1, max_length=64)
    email: str = Field(default="")


@router.put("/me")
def update_me(
    req: UpdateMeRequest,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """修改当前用户信息（用户名、邮箱等）"""
    if req.username:
        existing = db.query(User).filter(
            User.username == req.username, User.id != current_user.id
        ).first()
        if existing:
            raise HTTPException(409, "用户名已被占用")
        current_user.username = req.username
    db.commit()
    return {"message": "已更新", "email": req.email, "username": current_user.username, "role": current_user.role}


# =========================
# 修改密码（兼容 /me/password 和 /password）
# =========================
@router.put("/me/password")
def change_password_me(
    req: PasswordChangeRequest,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    pwd = req.new_password
    old = req.old_password
    if not old or not pwd:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请提供原密码和新密码")
    if not verify_password(old, current_user.password_hash):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="原密码错误")
    current_user.password_hash = hash_password(pwd)
    db.commit()
    logger.info(f"用户 {current_user.username} 修改密码")
    try:
        from routes.admin_routes import _add_log
        _add_log("reset_password", current_user.username, "修改密码")
    except Exception:
        pass
    return {"message": "密码已更新"}


@router.put("/password")
def change_password(
    req: PasswordChangeRequest,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    return change_password_me(req, current_user, db)
