# Organization: zhanggaoming
"""翻译记忆与术语"""
import re
from thefuzz import fuzz
from typing import Optional
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from loguru import logger
from models import TranslationMemory, Term

# P2-8: 格式标记检测（[前文:...]/[术语：...] 等：1-4 中文字 + 中英文冒号 + 内容 + ]）。
# 简繁通吃（\u4e00-\u9fff 覆盖），[^\]]* 线性无回溯；用于跳过含标记的污染文本。
_BAD_MARKER_RE = re.compile(r'\[[\u4e00-\u9fff]{1,4}[：:][^\]]*\]')

# ═══════════════════════════════════════════
# Redis 命中率计数器
# ═══════════════════════════════════════════
def _incr_memory_counter(key: str):
    try:
        import redis as _redis
        import os as _os
        r = _redis.Redis(host=_os.environ.get("REDIS_HOST", "redis"), port=6379,
                         socket_connect_timeout=1, socket_timeout=1)
        r.incr(key)
    except Exception:
        pass


# ═══════════════════════════════════════════
# 术语替换
# ═══════════════════════════════════════════

def apply_terms(text: str, target_lang: str, db: Session, user_id: int = None) -> str:
    """用术语库中的映射替换文本中的源术语为译文术语。

    CJK 文本用 str.replace 直接替换（\b 对 CJK 无效），
    纯 ASCII 术语保留 \b 边界匹配避免 "AI" 误匹配 "MAIL"。
    按术语长度降序排列，长术语优先。
    """
    query = db.query(Term).filter(Term.target_lang == target_lang, Term.enabled == True)

    if user_id is not None:
        query = query.filter(
            (Term.user_id == user_id) | (Term.user_id.is_(None))
        )

    terms = query.all()
    terms = sorted(terms, key=lambda t: len(t.source_term), reverse=True)

    # ── 精确替换（已支持子串匹配）──
    hit_count = 0
    original_text = text
    for term in terms:
        src = term.source_term
        tgt = term.target_term
        has_cjk = bool(re.search(r'[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff\uac00-\ud7af]', src))

        if has_cjk:
            if term.case_sensitive:
                before = text
                text = text.replace(src, tgt)
                if text != before:
                    hit_count += 1
            else:
                pattern = re.compile(re.escape(src), re.IGNORECASE)
                before = text
                text = pattern.sub(tgt, text)
                if text != before:
                    hit_count += 1
        else:
            flags = 0 if term.case_sensitive else re.IGNORECASE
            pattern = re.compile(r'\b' + re.escape(src) + r'\b', flags)
            before = text
            text = pattern.sub(tgt, text)
            if text != before:
                hit_count += 1

    # ── 模糊回退：对未命中的 CJK 术语，用 rapidfuzz 找近似匹配 ──
    if hit_count == 0 and len(original_text) > 4:
        from rapidfuzz import fuzz as _fuzz
        for term in terms:
            src = term.source_term
            tgt = term.target_term
            if len(src) < 3:
                continue
            # 在原文中滑动窗口找与术语相似度 >= 85% 的片段
            best_score = 0
            best_start = 0
            for i in range(len(text) - len(src) + 1):
                window = text[i:i + len(src)]
                score = _fuzz.ratio(src.lower(), window.lower())
                if score > best_score:
                    best_score = score
                    best_start = i
            if best_score >= 85:
                text = text[:best_start] + tgt + text[best_start + len(src):]
                hit_count += 1
                logger.info(f"[术语模糊] 命中 (score={best_score}): {src} → {tgt}")

    return text


def verify_terms_applied(text: str, target_lang: str, db: Session, user_id: int = None) -> list:
    """翻译后校验：检查翻译结果中术语是否都生效了。

    逻辑修正：检查译文中是否仍残留源术语（而非检查目标术语是否出现）。
    原逻辑用 target_present 判断"译文里有没有目标术语"——这会导致：
    如果译文中某个词恰好匹配目标术语，就被误判为"术语已生效"。
    """
    query = db.query(Term).filter(Term.target_lang == target_lang)
    if user_id is not None:
        query = query.filter((Term.user_id == user_id) | (Term.user_id.is_(None)))

    import re as _re
    missing = []
    for term in query.all():
        # 用词边界检查源术语是否仍残留在译文中
        pattern = _re.compile(r'\b' + _re.escape(term.source_term) + r'\b', _re.IGNORECASE)
        source_present = bool(pattern.search(text))
        if source_present:
            missing.append(term.source_term)
    return missing


# ═══════════════════════════════════════════
# 翻译记忆查询
# ═══════════════════════════════════════════

def query_memory(source_text: str, source_lang: str, target_lang: str, db: Session, user_id: int = None) -> Optional[str]:
    # 统一 Unicode、空白和换行，避免同一段文本因格式差异无法命中。
    import unicodedata
    def normalize_memory_text(value: str) -> str:
        value = unicodedata.normalize("NFKC", value or "")
        return re.sub(r"\s+", " ", value).strip()

    normalized_query = normalize_memory_text(source_text)
    filters = [TranslationMemory.target_lang == target_lang]
    if source_lang != "auto":
        filters.append(TranslationMemory.source_lang == source_lang)

    if user_id is not None:
        filters.append(
            (TranslationMemory.user_id == user_id) | (TranslationMemory.user_id.is_(None))
        )

    memories = db.query(TranslationMemory).filter(*filters).all()

    _incr_memory_counter("translator:memory:queries:total")

    if not memories:
        return None

    # 精确命中优先于语义/模糊命中，避免相似句被错误替换。
    exact_matches = [m for m in memories if normalize_memory_text(m.source_text) == normalized_query]
    if exact_matches:
        exact = max(exact_matches, key=lambda m: m.usage_count or 0)
        exact.usage_count = (exact.usage_count or 0) + 1
        db.commit()
        _incr_memory_counter("translator:memory:hits:total")
        return exact.target_text

    # LIKE 预筛选：用 source_text 的前几个字符缩小候选集
    prefix = source_text[:3].strip()
    if len(prefix) >= 2:
        candidates = [m for m in memories if prefix in m.source_text]
        if candidates:
            memories = candidates

    # 1. 向量语义匹配（优先，可选）
    try:
        from services.embeddings import find_best_match as embedding_search
        candidates = [(m.source_text, m.target_text) for m in memories]
        result = embedding_search(source_text, candidates)
        if result:
            # 交叉验证：embedding 可能对非英语文本产生假匹配，
            # 用 fuzzy ratio 兜底，fuzzy<50 说明文本完全不相关，拒绝 embedding 结果
            for m in memories:
                if m.target_text == result:
                    fuzzy_score = fuzz.ratio(normalized_query.lower(), normalize_memory_text(m.source_text).lower())
                    if fuzzy_score >= 75:
                        m.usage_count = (m.usage_count or 0) + 1
                        db.commit()
                        _incr_memory_counter("translator:memory:hits:total")
                        return result
                    else:
                        logger.debug(f"Memory embedding 假匹配被 fuzzy 拒绝: "
                                     f"fuzzy={fuzzy_score} query={source_text[:40]}... matched={m.source_text[:40]}...")
                        break
            # 找不到对应 source_text 或 fuzzy 不过，回退
    except (ImportError, Exception):
        pass  # embedding 不可用时跳过，回退 fuzzy

    # 2. Fuzzy 字符串匹配（回退）
    best_match = None
    best_score = 0

    for mem in memories:
        score = fuzz.ratio(normalized_query.lower(), normalize_memory_text(mem.source_text).lower())
        # 长文本要求更高相似度，降低相似但语义不同的误命中。
        threshold = 88 if len(normalized_query) >= 20 else 82
        if score >= threshold and score > best_score:
            best_score = score
            best_match = mem

    if best_match:
        best_match.usage_count = (best_match.usage_count or 0) + 1
        db.commit()
        _incr_memory_counter("translator:memory:hits:total")
        return best_match.target_text
    return None


# ═══════════════════════════════════════════
# 词级记忆：按单词/字存储，提高复用率
# ═══════════════════════════════════════════

def _segment_text(text: str) -> list:
    """将文本切分为词级单元。

    CJK 文本用 2-4 字符滑动窗口提取 n-gram，
    非 CJK 文本按空格和标点切分。
    """
    tokens = set()
    has_cjk = bool(re.search(r'[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]', text))

    if has_cjk:
        # CJK n-gram（2-4 字符）
        clean = re.sub(r'[\s\d\W_]+', '', text)
        for n in (4, 3, 2):
            for i in range(len(clean) - n + 1):
                token = clean[i:i + n]
                if len(token) >= 2:
                    tokens.add(token)
    else:
        # ASCII 按空格/标点切分
        parts = re.split(r'[\s,.;:!?()\[\]{}"\'/\\@#$%^&*+=<>|~`-]+', text)
        for p in parts:
            p = p.strip()
            if len(p) >= 2:
                tokens.add(p.lower())

    return list(tokens)[:30]  # 限制数量，避免膨胀


def query_words(source_text: str, source_lang: str, target_lang: str,
                db: Session, user_id: int = None) -> dict:
    """词级记忆查询：在输入文本中查找已存储的记忆片段。

    对记忆库中每个 source_text，检查它是否为输入文本的子串，
    匹配则返回 {matched_source: target_text}。
    长的匹配优先，避免重叠。
    """
    filters = [TranslationMemory.target_lang == target_lang]
    if source_lang != "auto":
        filters.append(TranslationMemory.source_lang == source_lang)
    if user_id is not None:
        filters.append(
            (TranslationMemory.user_id == user_id) | (TranslationMemory.user_id.is_(None))
        )

    memories = db.query(TranslationMemory).filter(*filters).all()
    if not memories:
        return {}

    # 按 source_text 长度降序，长的优先匹配
    memories.sort(key=lambda m: len(m.source_text), reverse=True)
    results = {}
    used_positions = set()  # 已替换的字符位置，避免重叠

    for mem in memories:
        src = mem.source_text
        if len(src) < 3:
            continue

        # 在输入文本中查找子串
        pos = source_text.find(src)
        if pos >= 0:
            # 检查是否与其他匹配重叠
            positions = set(range(pos, pos + len(src)))
            if not positions & used_positions:
                results[src] = mem.target_text
                used_positions |= positions

    if results:
        logger.info(f"[词级记忆] 命中 {len(results)} 个片段")

    return results


def apply_word_memory(text: str, word_map: dict) -> str:
    """将词级记忆替换应用到文本中。长的词优先，避免重叠替换。"""
    if not word_map:
        return text

    import re
    # 按长度降序排列，长的优先
    sorted_words = sorted(word_map.keys(), key=len, reverse=True)

    for word in sorted_words:
        # 只在 word 独立出现时替换（CJK 中检查前后字符边界）
        target = word_map[word]
        # 使用前后瞻避免重叠：前后不能是 CJK 字符（防止部分替换）
        has_cjk = bool(re.search(r'[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]', word[0]))
        if has_cjk:
            # CJK：直接替换（已按长度排序，长的优先，避免短词覆盖长词结果）
            if word in text:
                text = text.replace(word, target, 1)
        else:
            # ASCII：用单词边界
            text = re.sub(r'\b' + re.escape(word) + r'\b', target, text)

    return text


def save_word_pairs(source_text: str, target_text: str, source_lang: str,
                    target_lang: str, db: Session, user_id: int = None) -> int:
    """从翻译对中提取词级配对并写入记忆库。

    只保存最长的 n-gram（4→3→2 字符依次尝试），避免短片段污染。
    返回写入的词对数量。
    """
    has_cjk = bool(re.search(r'[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]', source_text))
    tokens = []

    if has_cjk:
        clean = re.sub(r'[\s\d\W_]+', '', source_text)
        # 只保存 4-gram 和 3-gram，跳过 2-gram（太短易误匹配）
        for n in (4, 3):
            seen = set()
            for i in range(len(clean) - n + 1):
                token = clean[i:i + n]
                if token not in seen:
                    seen.add(token)
                    tokens.append(token)
    else:
        parts = re.split(r'[\s,.;:!?()\[\]{}"\'/\\@#$%^&*+=<>|~`-]+', source_text)
        for p in parts:
            p = p.strip().lower()
            if len(p) >= 3:
                tokens.append(p)

    if not tokens:
        return 0

    count = 0
    for word in tokens[:20]:
        # 估算目标词：按长度比例
        ratio = len(word) / max(len(source_text), 1)
        target_len = max(3, int(len(target_text) * ratio + 2))
        target_word = target_text[:target_len] if target_len < len(target_text) else target_text

        try:
            mem = TranslationMemory(
                user_id=user_id,
                source_lang=source_lang,
                target_lang=target_lang,
                source_text=word,
                target_text=target_word,
                usage_count=1,
            )
            db.add(mem)
            db.commit()
            count += 1
        except IntegrityError:
            db.rollback()
            existing = db.query(TranslationMemory).filter(
                TranslationMemory.source_text == word,
                TranslationMemory.target_lang == target_lang,
                TranslationMemory.source_lang == source_lang,
            ).first()
            if existing:
                existing.usage_count = (existing.usage_count or 0) + 1
                db.commit()

    return count


# ═══════════════════════════════════════════
# 记忆去重写入
# ═══════════════════════════════════════════

def save_memory(source_text: str, source_lang: str, target_lang: str, translated_text: str, db: Session, user_id: int = None) -> None:
    # R2: 匿名任务（user_id 为空）不写入记忆库，避免污染所有用户的查询
    if user_id is None:
        return
    # 跳过含格式标记的污染文本（P2-8：修正 \\[ 转义 bug，覆盖简繁/多标记/多行）
    if _BAD_MARKER_RE.search(source_text or "") or _BAD_MARKER_RE.search(translated_text or ""):
        return

    # 跳过太短或纯 n-gram 碎片
    if len(source_text) < 6:
        return

    try:
        mem = TranslationMemory(
            user_id=user_id,
            source_lang=source_lang,
            target_lang=target_lang,
            source_text=source_text,
            target_text=translated_text,
            usage_count=1,
        )
        db.add(mem)
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.query(TranslationMemory).filter(
            TranslationMemory.source_text == source_text,
            TranslationMemory.target_lang == target_lang,
            TranslationMemory.source_lang == source_lang,
            # 用户隔离：仅命中同一用户的记录（user_id 为空的匿名记忆单独匹配 NULL）
            (TranslationMemory.user_id.is_(None) if user_id is None
             else TranslationMemory.user_id == user_id),
        ).first()
        if existing:
            existing.usage_count = (existing.usage_count or 0) + 1
            db.commit()

    # ── 自动提取候选词对到术语库（disabled，待用户审核启用）──
    _suggest_terms(source_text, translated_text, source_lang, target_lang, db, user_id)


def _suggest_terms(source_text: str, target_text: str, source_lang: str,
                   target_lang: str, db: Session, user_id: int = None):
    """【已停用】术语自动提取。

    原实现用 n-gram 滑动窗口把整句切成 3-4 字碎片当"术语"，目标词直接取译文开头，
    且完全不清洗标记。生产了 483 条纯垃圾、0 条真实术语（如 "去公园散"→"今日は天気が良い"、
    "管理され"→"例如：是否明确"、"×：延期／"）。

    架构决策：术语库只应存**真实词对**（专业词汇），来源为手动添加或 Excel 批量导入
    （/api/terms/import）；整句级记忆由 TranslationMemory 负责（≥6 字整句）。二者职责分离，
    不从普通翻译文本自动碎片提取。故此处直接返回，不再生成任何术语。
    """
    return

    # ─── 以下为废弃的旧实现，保留仅作存档，永不执行 ───
    import re
    has_cjk = bool(re.search(r'[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]', source_text))
    if not has_cjk:
        return

    # 提取 3-4 字符 CJK 短语
    clean = re.sub(r'[\s\d\W_]+', '', source_text)
    if len(clean) < 6:
        return

    seen = set()
    for n in (4, 3):
        for i in range(len(clean) - n + 1):
            token = clean[i:i + n]
            if token in seen:
                continue
            seen.add(token)

    # 只取出现频率最高的几个（避免碎片化）
    candidates = list(seen)[:5]
    for token in candidates:
        # 估算目标词
        ratio = len(token) / max(len(source_text), 1)
        tgt_len = max(3, int(len(target_text) * ratio + 3))
        tgt_word = target_text[:tgt_len] if tgt_len < len(target_text) else target_text

        # 避免重复
        existing = db.query(Term).filter(
            Term.source_term == token,
            Term.target_lang == target_lang,
            (Term.user_id == user_id) | (Term.user_id.is_(None)),
        ).first()
        if existing:
            continue

        try:
            db.add(Term(
                user_id=user_id,
                source_lang=source_lang,
                source_term=token,
                target_term=tgt_word,
                target_lang=target_lang,
                category="auto-suggest",
                enabled=False,
            ))
            db.commit()
        except Exception:
            db.rollback()