# Organization: zhanggaoming
"""
ORM 模型定义 — User / Task / TranslationMemory / Term
"""
from datetime import datetime
from sqlalchemy import (
    Column, Integer, String, Text, DateTime, Boolean, Float, ForeignKey, UniqueConstraint, Index,
)
from sqlalchemy.orm import relationship
from database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    password_hash = Column(String(256), nullable=False)
    role = Column(String(16), default="user")  # "admin" | "user"
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login = Column(DateTime, nullable=True)
    last_login_ip = Column(String(64), nullable=True)  # 最近登录 IP

    tasks = relationship("Task", back_populates="user", cascade="all, delete-orphan")


class Task(Base):
    __tablename__ = "tasks"

    id = Column(String(64), primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    type = Column(String(32), default="text", index=True)  # "text" | "document"
    file_id = Column(String(256), nullable=True)  # MinIO object name，用于 Worker 重启后恢复任务
    filename = Column(String(256), nullable=True)
    source_lang = Column(String(16), default="auto")
    target_lang = Column(String(32), default="Chinese")
    status = Column(String(16), default="pending", index=True)
    progress = Column(Float, default=0.0)
    error = Column(Text, nullable=True)
    result_path = Column(String(512), nullable=True)
    retry_count = Column(Integer, default=0)
    trace_id = Column(String(64), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, index=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    user = relationship("User", back_populates="tasks")


class TranslationMemory(Base):
    __tablename__ = "translation_memory"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    source_lang = Column(String(16), default="auto")
    target_lang = Column(String(32), nullable=False, index=True)
    source_text = Column(Text, nullable=False)
    target_text = Column(Text, nullable=False)
    usage_count = Column(Integer, default=1)
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("user_id", "source_text", "target_lang", "source_lang", name="uq_memory_user_text"),
    )


class Term(Base):
    __tablename__ = "terms"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    source_lang = Column(String(16), default="auto")
    source_term = Column(String(256), nullable=False)
    target_term = Column(String(256), nullable=False)
    target_lang = Column(String(32), nullable=False, index=True)
    case_sensitive = Column(Boolean, default=False)
    category = Column(String(64), default="")
    enabled = Column(Boolean, default=True)
    review_status = Column(String(16), default="")   # 术语校验结果："ok"/"suspect"/""（未校验）
    review_note = Column(String(256), default="")     # 校验说明 / 更佳译法建议
    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("idx_terms_user_lang", "user_id", "target_lang"),
    )


class AuditLog(Base):
    """管理员操作日志 — 持久化到数据库，容器重启不丢失"""
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    action = Column(String(32), nullable=False, index=True)
    username = Column(String(64), nullable=False)
    detail = Column(String(256), default="")
    status = Column(String(16), default="success")
    created_at = Column(DateTime, default=datetime.utcnow, index=True)


class RevokedToken(Base):
    """P1-2: 已登出 JWT 的撤销记录（jti 黑名单）。

    持久化到 SQLite，不依赖 Redis（避免 allkeys-lru 驱逐/重启丢失），
    与 Celery 队列完全分离。过期行由 init 时清理。
    """
    __tablename__ = "revoked_tokens"

    jti = Column(String(64), primary_key=True, index=True)
    expires_at = Column(DateTime, index=True, nullable=False)
