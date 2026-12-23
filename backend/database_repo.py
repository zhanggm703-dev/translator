# Organization: zhanggaoming
"""数据库访问层：统一 session 管理 + 常用查询。"""

from contextlib import contextmanager

from database import SessionLocal


@contextmanager
def get_session():
    """提供一个自动提交/回滚/关闭的数据库会话。"""
    db = SessionLocal()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
