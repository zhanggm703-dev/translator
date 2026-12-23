# Organization: zhanggaoming
"""
数据库初始化 — SQLAlchemy engine + session + 建表 + 自动迁移
"""
import re
import threading
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base
from loguru import logger

from config import DATABASE_URL

# =========================
# Engine
# =========================
_is_sqlite = "sqlite" in DATABASE_URL
_connect_args = {"check_same_thread": False} if _is_sqlite else {}

# SQLite (WAL 模式): 使用 NullPool，每个 session 独立连接
# 避免 StaticPool 在多线程（主任务线程 + 暂停监控线程）下共享同一连接导致
# "Cannot operate on a closed database" 竞态崩溃
if _is_sqlite:
    from sqlalchemy.pool import NullPool
    engine = create_engine(
        DATABASE_URL,
        connect_args=_connect_args,
        poolclass=NullPool,
        echo=False,
    )
else:
    engine = create_engine(
        DATABASE_URL,
        connect_args=_connect_args,
        echo=False,
        pool_recycle=3600,
        pool_pre_ping=True,
    )

# =========================
# Session
# =========================
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# =========================
# Base
# =========================
Base = declarative_base()

# =========================
# SQLite 外键
# =========================
if _is_sqlite:
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()

# 迁移锁，防止多 worker 同时迁移
_migrate_lock = threading.Lock()


def init_db():
    """创建所有表（幂等）+ 自动迁移缺失列 + 清理过期日志"""
    import models  # noqa: F401 — 确保所有模型被注册
    Base.metadata.create_all(bind=engine)
    _migrate_columns()
    _fix_memory_unique_constraint()
    _purge_old_logs()
    _purge_revoked_tokens()


def _purge_old_logs():
    """删除 90 天前的操作日志，防止表无限增长"""
    from datetime import datetime as _dt, timedelta as _td
    try:
        db = SessionLocal()
        from models import AuditLog
        cutoff = _dt.utcnow() - _td(days=90)
        deleted = db.query(AuditLog).filter(AuditLog.created_at < cutoff).delete()
        db.commit()
        if deleted:
            from loguru import logger
            logger.info(f"清理过期操作日志: {deleted} 条")
    except Exception:
        pass
    finally:
        try:
            db.close()
        except Exception:
            pass


def _purge_revoked_tokens():
    """P1-2: 清理已过期的 JWT 撤销记录。"""
    try:
        db = SessionLocal()
        from models import RevokedToken
        from datetime import datetime as _dt
        db.query(RevokedToken).filter(RevokedToken.expires_at < _dt.utcnow()).delete()
        db.commit()
    except Exception:
        pass
    finally:
        try:
            db.close()
        except Exception:
            pass


def _reflect_model_columns():
    """从 SQLAlchemy 元数据反射各表的期望列名集合。

    返回 {table_name: {col_name, ...}}，其中 col_name 是 ORM Column 名。
    排除关系属性（relationship）。
    """
    from sqlalchemy.orm import RelationshipProperty
    expected = {}
    for table_name, table in Base.metadata.tables.items():
        # 只处理我们关心的表
        if table_name not in ("users", "tasks", "translation_memory", "terms"):
            continue
        cols = set()
        for col in table.columns:
            cols.add(col.name)
        # 也加入 mapped_column（declarative 方式定义的列也在这里）
        expected[table_name] = cols
    return expected


def _col_type_sql(col_type_str: str) -> str:
    """将 SQLAlchemy 列类型转成 SQLite 兼容的类型字符串。"""
    upper = col_type_str.upper()
    if "BOOLEAN" in upper:
        return "BOOLEAN"
    if "INTEGER" in upper or "BIGINT" in upper or "SMALLINT" in upper:
        return "INTEGER"
    if "FLOAT" in upper or "DOUBLE" in upper or "DECIMAL" in upper or "NUMERIC" in upper:
        return "FLOAT"
    if "DATETIME" in upper or "DATE" in upper or "TIMESTAMP" in upper:
        return "DATETIME"
    if "TEXT" in upper or "CLOB" in upper:
        return "TEXT"
    # VARCHAR(N), CHAR(N), STRING → TEXT
    return "TEXT"


def _col_default_sql(col_type_str: str, col_name: str) -> str:
    """根据列类型和名称推断合适的 SQL 默认值字符串。"""
    upper_type = col_type_str.upper()
    if col_name == "is_active":
        return "1"
    if col_name == "source_lang":
        return "'auto'"
    if col_name == "target_lang":
        return "'Chinese'"
    if col_name in ("created_at", "updated_at"):
        return "CURRENT_TIMESTAMP"
    if "BOOLEAN" in upper_type:
        return "0"
    if "INTEGER" in upper_type or "BIGINT" in upper_type or "SMALLINT" in upper_type:
        return "0"
    if "FLOAT" in upper_type or "DOUBLE" in upper_type:
        return "0.0"
    return "''"


def _migrate_columns():
    """自动添加缺失的列（从模型元数据反射，不再硬编码）"""
    if not _is_sqlite:
        return
    with _migrate_lock:
        try:
            conn = engine.raw_connection()
            cursor = conn.cursor()
            expected = _reflect_model_columns()

            for table_name, model_cols in expected.items():
                cursor.execute(f"PRAGMA table_info({table_name})")
                existing_cols = {row[1] for row in cursor.fetchall()}
                # 同时获取列类型，用于推断 SQL 类型
                cursor.execute(f"PRAGMA table_info({table_name})")
                existing_info = {row[1]: row[2] for row in cursor.fetchall()}

                for col_name in model_cols:
                    if col_name in existing_cols:
                        continue

                    # 从 SQLAlchemy 元数据获取列类型
                    sa_col = Base.metadata.tables[table_name].columns.get(col_name)
                    col_type_str = str(sa_col.type) if sa_col is not None else "TEXT"
                    sql_type = _col_type_sql(col_type_str)
                    sql_default = _col_default_sql(col_type_str, col_name)

                    cursor.execute(
                        f"ALTER TABLE {table_name} ADD COLUMN {col_name} {sql_type} DEFAULT {sql_default}"
                    )
                    logger.info(f"自动迁移: {table_name}.{col_name} ({sql_type})")

            conn.commit()
            conn.close()
            _fix_sqlite_check_constraints()
        except Exception as e:
            logger.warning(f"列迁移失败（可忽略，数据库可能已是最新）: {e}")


def _fix_sqlite_check_constraints():
    """清除 tasks 表上可能残留的旧 CHECK 约束。

    老版本可能通过 CheckConstraint 限制了 status 的合法值，
    SQLite 不支持 ALTER TABLE DROP CONSTRAINT，必须重建表。
    """
    try:
        conn = engine.raw_connection()
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(tasks)")
        columns = cursor.fetchall()
        if not columns:
            conn.close()
            return

        cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='tasks'")
        create_sql = (cursor.fetchone() or [""])[0]
        if "CHECK" not in create_sql.upper():
            conn.close()
            return

        logger.warning("检测到 tasks 表有旧 CHECK 约束，开始重建...")

        col_names = [c[1] for c in columns]
        clean_sql = re.sub(r',?\s*CHECK\s*\([^)]*\)', '', create_sql, flags=re.IGNORECASE)
        clean_sql = clean_sql.replace('"tasks"', '"tasks_new"', 1).replace("tasks", "tasks_new", 1)

        cursor.execute("DROP TABLE IF EXISTS tasks_new")
        cursor.execute(clean_sql)

        cols_str = ", ".join(f'"{c}"' for c in col_names)
        cursor.execute(f"INSERT INTO tasks_new ({cols_str}) SELECT {cols_str} FROM tasks")

        cursor.execute("DROP TABLE tasks")
        cursor.execute("ALTER TABLE tasks_new RENAME TO tasks")

        conn.commit()
        conn.close()
        logger.info("tasks 表 CHECK 约束已清除")

    except Exception as e:
        logger.warning(f"CHECK 约束修复失败（如数据库正常可忽略）: {e}")


def _fix_memory_unique_constraint():
    """确保 translation_memory 唯一约束包含 user_id（多用户隔离）。

    旧库约束为 (source_text, target_lang, source_lang)，跨用户存相同句子会互相冲突
    （后存者回退、无法各自积累）。SQLite 无法 ALTER 约束，用 ORM 元数据 DDL 重建表并搬运数据。
    检测依据：现有建表 SQL 的 UNIQUE(...) 是否已包含 user_id。
    """
    if not _is_sqlite:
        return
    with _migrate_lock:
        conn = None
        try:
            from models import TranslationMemory
            from sqlalchemy.schema import CreateTable, CreateIndex
            import sqlite3
            db_path = DATABASE_URL.replace("sqlite:///", "")
            # 独立 sqlite3 连接并关闭外键校验：旧数据可能含孤儿 user_id（用户已删未级联），
            # 迁移只需搬列值，不能因外键校验阻断而丢数据。
            conn = sqlite3.connect(db_path, timeout=30)
            conn.execute("PRAGMA foreign_keys=OFF")
            cursor = conn.cursor()
            cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='translation_memory'")
            row = cursor.fetchone()
            if not row:
                conn.close()
                return
            create_sql = row[0] or ""
            m = re.search(r"UNIQUE\s*\(([^)]*)\)", create_sql, re.IGNORECASE)
            if m and "user_id" in m.group(1):
                conn.close()
                return  # 已是含 user_id 的新约束

            logger.warning("translation_memory 唯一约束不含 user_id，开始重建...")
            cursor.execute("ALTER TABLE translation_memory RENAME TO translation_memory_old")
            # 用 ORM 元数据生成建表 DDL（单一真值，含新约束，不含索引）
            cursor.execute(str(CreateTable(TranslationMemory.__table__).compile(bind=engine)))
            cols = ",".join(c.name for c in TranslationMemory.__table__.columns)
            cursor.execute(f"INSERT INTO translation_memory ({cols}) SELECT {cols} FROM translation_memory_old")
            # 先删旧表以释放旧索引名（SQLite 索引名全局唯一）
            cursor.execute("DROP TABLE translation_memory_old")
            for idx in TranslationMemory.__table__.indexes:
                cursor.execute(str(CreateIndex(idx).compile(bind=engine)))
            conn.commit()
            conn.close()
            logger.info("translation_memory 重建完成（唯一约束含 user_id）")
        except Exception as e:
            logger.warning(f"记忆表唯一约束迁移失败（如数据库正常可忽略）: {e}")
            try:
                if conn:
                    conn.rollback()
                    conn.close()
            except Exception:
                pass
