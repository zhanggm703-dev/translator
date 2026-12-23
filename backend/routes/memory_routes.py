# Organization: zhanggaoming
"""
记忆库 / 术语库路由
"""
from fastapi import APIRouter, Depends, HTTPException, Query, File, UploadFile
from sqlalchemy.orm import Session
from pydantic import BaseModel, Field
from typing import Optional
from loguru import logger

from auth import get_db, require_user
from models import User, TranslationMemory, Term

router = APIRouter(tags=["memory"])


# =========================
# Schemas
# =========================
class MemoryCreate(BaseModel):
    source_lang: str = Field(default="auto")
    target_lang: str = Field(default="Chinese")
    source_text: str = Field(..., min_length=1)
    target_text: str = Field(..., min_length=1)


class MemoryUpdate(BaseModel):
    source_lang: Optional[str] = None
    target_lang: Optional[str] = None
    source_text: Optional[str] = None
    target_text: Optional[str] = None


class TermCreate(BaseModel):
    source_lang: str = Field(default="auto")
    source_term: str = Field(..., min_length=1)
    target_term: str = Field(..., min_length=1)
    target_lang: str = Field(default="Chinese")
    case_sensitive: bool = False
    category: str = ""
    enabled: bool = True


class TermUpdate(BaseModel):
    source_lang: Optional[str] = None
    source_term: Optional[str] = None
    target_term: Optional[str] = None
    target_lang: Optional[str] = None
    case_sensitive: Optional[bool] = None
    category: Optional[str] = None
    enabled: Optional[bool] = None


# =========================
# 记忆库
# =========================
@router.get("/api/memory")
def list_memories(
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
    target_lang: Optional[str] = Query(default=None),
    skip: int = Query(default=0),
    limit: int = Query(default=50, le=500),
    search: Optional[str] = Query(default=None),
):
    query = db.query(TranslationMemory)
    query = query.filter(
        (TranslationMemory.user_id == current_user.id) |
        (TranslationMemory.user_id.is_(None))
    )
    if target_lang:
        query = query.filter(TranslationMemory.target_lang == target_lang)
    if search:
        query = query.filter(
            TranslationMemory.source_text.contains(search) |
            TranslationMemory.target_text.contains(search)
        )

    total = query.count()
    items = query.order_by(TranslationMemory.usage_count.desc()).offset(skip).limit(limit).all()

    return {
        "items": [
            {
                "_id": m.id,
                "id": m.id,
                "source_lang": m.source_lang,
                "target_lang": m.target_lang,
                "source_text": m.source_text,
                "target_text": m.target_text,
                "usage_count": m.usage_count,
            }
            for m in items
        ],
        "total": total,
    }


@router.post("/api/memory")
def create_memory(
    req: MemoryCreate,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    mem = TranslationMemory(
        user_id=current_user.id,
        source_lang=req.source_lang,
        target_lang=req.target_lang,
        source_text=req.source_text,
        target_text=req.target_text,
    )
    db.add(mem)
    db.commit()
    db.refresh(mem)
    logger.info(f"记忆库添加: {req.source_text[:50]}...")
    return {
        "_id": mem.id,
        "id": mem.id,
        "source_lang": mem.source_lang,
        "target_lang": mem.target_lang,
        "source_text": mem.source_text,
        "target_text": mem.target_text,
        "usage_count": mem.usage_count,
    }


@router.put("/api/memory/{memory_id}")
def update_memory(
    memory_id: int,
    req: MemoryUpdate,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    mem = db.query(TranslationMemory).filter(TranslationMemory.id == memory_id).first()
    if not mem:
        raise HTTPException(404, "记录不存在")
    # 共享记忆（user_id 为空）由系统生成，管理员可以维护；普通用户只能修改自己的记忆。
    if mem.user_id not in (current_user.id, None) and current_user.role != "admin":
        raise HTTPException(403, "无权限")

    if req.source_text is not None:
        mem.source_text = req.source_text
    if req.target_text is not None:
        mem.target_text = req.target_text
    if req.source_lang is not None:
        mem.source_lang = req.source_lang
    if req.target_lang is not None:
        mem.target_lang = req.target_lang
    db.commit()
    db.refresh(mem)
    return {
        "_id": mem.id,
        "id": mem.id,
        "source_lang": mem.source_lang,
        "target_lang": mem.target_lang,
        "source_text": mem.source_text,
        "target_text": mem.target_text,
        "usage_count": mem.usage_count,
    }


@router.delete("/api/memory/{memory_id}")
def delete_memory(
    memory_id: int,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    mem = db.query(TranslationMemory).filter(TranslationMemory.id == memory_id).first()
    if not mem:
        raise HTTPException(404, "记录不存在")
    # 管理员可维护共享记忆，避免列表中显示的记录无法编辑/删除。
    if mem.user_id not in (current_user.id, None) and current_user.role != "admin":
        raise HTTPException(403, "无权限")
    db.delete(mem)
    db.commit()
    return {"message": "已删除"}


class BatchDeleteRequest(BaseModel):
    ids: list = Field(..., min_length=1)


@router.post("/api/memory/batch-delete")
def batch_delete_memory(
    req: BatchDeleteRequest,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """批量删除翻译记忆"""
    deleted = 0
    for mid in req.ids:
        mem = db.query(TranslationMemory).filter(TranslationMemory.id == mid).first()
        if not mem:
            continue
        if mem.user_id not in (current_user.id, None) and current_user.role != "admin":
            continue
        db.delete(mem)
        deleted += 1
    db.commit()
    logger.info(f"批量删除翻译记忆: {deleted}/{len(req.ids)} 条")
    return {"deleted": deleted}


@router.delete("/api/memory")
def clear_all_memory(
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """清空当前用户的所有翻译记忆"""
    query = db.query(TranslationMemory).filter(TranslationMemory.user_id == current_user.id)
    count = query.count()
    query.delete()
    db.commit()
    logger.info(f"清空翻译记忆: {count} 条")
    return {"deleted": count}


@router.post("/api/memory/clean")
def clean_corrupted_memory(
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """清理含 [前文:] [後文:] 标记的污染记忆条目"""
    query = db.query(TranslationMemory).filter(TranslationMemory.user_id == current_user.id)

    all_items = query.all()
    corrupted = [
        m for m in all_items
        if "[前文:" in (m.source_text or "") or "[後文:" in (m.source_text or "")
        or "[前文:" in (m.target_text or "") or "[後文:" in (m.target_text or "")
    ]
    for m in corrupted:
        db.delete(m)
    db.commit()
    logger.info(f"清理污染记忆: {len(corrupted)} 条")
    return {"cleaned": len(corrupted)}


@router.post("/api/memory/clean-fragments")
def clean_fragment_memory(
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """清理 n-gram 碎片记忆（长度 < 6 或纯数字/单字符碎片）"""
    query = db.query(TranslationMemory).filter(TranslationMemory.user_id == current_user.id)

    all_items = query.all()
    fragments = []
    import re
    for m in all_items:
        src = m.source_text or ""
        # n-gram 碎片特征：长度短、或源文本和目标文本相同、或含大量重复片段
        if len(src) < 6:
            fragments.append(m)
        elif re.match(r'^[a-zA-Z]{2,4}$', src):  # 纯 2-4 字母碎片
            fragments.append(m)
        elif len(src) <= 8 and re.search(r'[\u4e00-\u9fff]', src) and len(src) <= 4:
            fragments.append(m)  # 纯 2-4 字 CJK 碎片

    for m in fragments:
        db.delete(m)
    db.commit()
    logger.info(f"清理碎片记忆: {len(fragments)} 条")
    return {"cleaned": len(fragments)}


# =========================
# 术语库
# =========================
@router.get("/api/terms")
def list_terms(
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
    target_lang: Optional[str] = Query(default=None),
    skip: int = Query(default=0),
    limit: int = Query(default=100, le=1000),
    search: Optional[str] = Query(default=None),
):
    query = db.query(Term).filter(
        (Term.user_id == current_user.id) | (Term.user_id.is_(None))
    )
    if target_lang:
        query = query.filter(Term.target_lang == target_lang)
    if search:
        query = query.filter(
            Term.source_term.contains(search) |
            Term.target_term.contains(search)
        )

    total = query.count()
    items = query.order_by(Term.id.desc()).offset(skip).limit(limit).all()

    return {
        "items": [
            {
                "_id": t.id,
                "id": t.id,
                "source_lang": t.source_lang,
                "source_term": t.source_term,
                "target_term": t.target_term,
                "target_lang": t.target_lang,
                "case_sensitive": t.case_sensitive,
                "category": t.category or "",
                "enabled": t.enabled,
                "review_status": t.review_status or "",
                "review_note": t.review_note or "",
            }
            for t in items
        ],
        "total": total,
    }


@router.post("/api/terms")
def create_term(
    req: TermCreate,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    existing = db.query(Term).filter(
        Term.source_term == req.source_term,
        Term.target_lang == req.target_lang,
        (Term.user_id == current_user.id) | (Term.user_id.is_(None)),
    ).first()
    if existing:
        raise HTTPException(409, f"术语 '{req.source_term}' 已存在")

    term = Term(
        user_id=current_user.id,
        source_lang=req.source_lang,
        source_term=req.source_term,
        target_term=req.target_term,
        target_lang=req.target_lang,
        case_sensitive=req.case_sensitive,
        category=req.category,
        enabled=req.enabled,
    )
    db.add(term)
    db.commit()
    db.refresh(term)
    logger.info(f"术语添加: {req.source_term} → {req.target_term}")
    return {
        "_id": term.id,
        "id": term.id,
        "source_lang": term.source_lang,
        "source_term": term.source_term,
        "target_term": term.target_term,
        "target_lang": term.target_lang,
        "case_sensitive": term.case_sensitive,
        "category": term.category or "",
        "enabled": term.enabled,
    }


@router.put("/api/terms/{term_id}")
def update_term(
    term_id: int,
    req: TermUpdate,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    term = db.query(Term).filter(Term.id == term_id).first()
    if not term:
        raise HTTPException(404, "术语不存在")
    if term.user_id != current_user.id:
        raise HTTPException(403, "无权限修改此术语")

    if req.source_lang is not None:
        term.source_lang = req.source_lang
    if req.source_term is not None:
        term.source_term = req.source_term
    if req.target_term is not None:
        term.target_term = req.target_term
    if req.target_lang is not None:
        term.target_lang = req.target_lang
    if req.case_sensitive is not None:
        term.case_sensitive = req.case_sensitive
    if req.category is not None:
        term.category = req.category
    if req.enabled is not None:
        term.enabled = req.enabled
    db.commit()
    db.refresh(term)
    return {
        "_id": term.id,
        "id": term.id,
        "source_lang": term.source_lang,
        "source_term": term.source_term,
        "target_term": term.target_term,
        "target_lang": term.target_lang,
        "case_sensitive": term.case_sensitive,
        "category": term.category or "",
        "enabled": term.enabled,
    }


@router.delete("/api/terms/{term_id}")
def delete_term(
    term_id: int,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    term = db.query(Term).filter(Term.id == term_id).first()
    if not term:
        raise HTTPException(404, "术语不存在")
    if term.user_id != current_user.id:
        raise HTTPException(403, "无权限删除此术语")
    db.delete(term)
    db.commit()
    return {"message": "已删除"}


# ═══════════════════════════════════════════
# 批量导入 + TM 统计
# ═══════════════════════════════════════════

class TermBatchImport(BaseModel):
    items: list = Field(..., min_length=1)


@router.post("/api/terms/batch")
def batch_import_terms(
    req: TermBatchImport,
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """批量导入术语 [{source_term, target_term, target_lang, category}]"""
    added = 0
    skipped = 0
    for item in req.items:
        src = item.get("source_term", "").strip()
        tgt = item.get("target_term", "").strip()
        if not src or not tgt:
            skipped += 1
            continue
        existing = db.query(Term).filter(
            Term.source_term == src,
            Term.target_lang == item.get("target_lang", "Chinese"),
            (Term.user_id == current_user.id) | (Term.user_id.is_(None)),
        ).first()
        if existing:
            skipped += 1
            continue
        db.add(Term(
            user_id=current_user.id,
            source_lang=item.get("source_lang", "auto"),
            source_term=src,
            target_term=tgt,
            target_lang=item.get("target_lang", "Chinese"),
            category=item.get("category", ""),
        ))
        added += 1
    db.commit()
    logger.info(f"术语批量导入: {added} 条新增, {skipped} 条跳过")
    return {"added": added, "skipped": skipped}


@router.get("/api/tm/stats")
def tm_stats(
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """翻译记忆统计：术语数、记忆条数、跨文档命中率"""
    user_filter = (Term.user_id == current_user.id) | (Term.user_id.is_(None))
    term_count = db.query(Term).filter(user_filter, Term.enabled == True).count()

    tm_count = db.query(TranslationMemory).filter(
        (TranslationMemory.user_id == current_user.id) |
        (TranslationMemory.user_id.is_(None))
    ).count()

    # Redis 缓存命中统计（近似）
    try:
        import redis as _r
        rr = _r.Redis(host="redis", port=6379, socket_connect_timeout=1, socket_timeout=1)
        mem_hits = int(rr.get("translator:memory:hits:total") or 0)
        mem_queries = int(rr.get("translator:memory:queries:total") or 1)
    except Exception:
        mem_hits = 0
        mem_queries = 1

    return {
        "term_count": term_count,
        "memory_count": tm_count,
        "memory_hit_rate": round(mem_hits / max(mem_queries, 1) * 100, 1),
        "memory_hits": mem_hits,
        "memory_queries": mem_queries,
    }


# ═══════════════════════════════════════════
# Excel 模板下载 + 批量导入
# ═══════════════════════════════════════════

@router.get("/api/terms/template")
def download_term_template():
    """下载术语导入 Excel 模板"""
    from openpyxl import Workbook
    from io import BytesIO
    from fastapi.responses import StreamingResponse

    wb = Workbook()
    ws = wb.active
    ws.title = "术语导入模板"
    ws.append(["源术语", "目标术语", "目标语言", "分类"])
    # 示例行
    ws.append(["绿色建筑", "グリーンビルディング", "Japanese", "ISO"])
    ws.append(["风险评估", "リスク評価", "Japanese", "ISO"])
    ws.append(["安全管理", "安全管理", "Japanese", ""])
    ws.append(["质量认证", "品質認証", "Japanese", "ISO"])

    for col in ["A", "B", "C", "D"]:
        ws.column_dimensions[col].width = 20

    output = BytesIO()
    wb.save(output)
    output.seek(0)

    return StreamingResponse(
        output,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=term_template.xlsx"},
    )


@router.post("/api/terms/batch-excel")
async def import_terms_excel(
    file: UploadFile = File(...),
    current_user: User = Depends(require_user),
    db: Session = Depends(get_db),
):
    """从 Excel 文件批量导入术语"""
    from openpyxl import load_workbook
    from io import BytesIO

    content = await file.read()
    wb = load_workbook(filename=BytesIO(content), read_only=True)
    ws = wb.active

    added = 0
    skipped = 0
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or not row[0]:
            continue
        src = str(row[0]).strip()
        tgt = str(row[1]).strip() if len(row) > 1 and row[1] else src
        tgt_lang = str(row[2]).strip() if len(row) > 2 and row[2] else "Chinese"
        cat = str(row[3]).strip() if len(row) > 3 and row[3] else ""

        existing = db.query(Term).filter(
            Term.source_term == src,
            Term.target_lang == tgt_lang,
            (Term.user_id == current_user.id) | (Term.user_id.is_(None)),
        ).first()
        if existing:
            skipped += 1
            continue

        db.add(Term(
            user_id=current_user.id,
            source_term=src,
            target_term=tgt,
            target_lang=tgt_lang,
            category=cat,
            enabled=True,
        ))
        added += 1

    db.commit()
    logger.info(f"Excel批量导入术语: {added} 新增, {skipped} 跳过")
    return {"added": added, "skipped": skipped}