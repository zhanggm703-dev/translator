# Organization: zhanggaoming
"""术语自动校准服务（空闲期 LLM 校准）— 用 qwen2.5:3b。

两条职责：
1. extract_candidates  — 从翻译记忆(TranslationMemory)的双语整句对里，让 LLM 抽取**真正的术语词对**，
   写入 terms（category='llm-calibrated', enabled=False），待人工审核。
2. verify_existing      — 用 LLM 校验术语库里已启用术语的译法是否准确专业，标记 review_status=ok/suspect。

设计原则（吸取旧 n-gram _suggest_terms 的教训）：
- 由 LLM 做语义抽取，而非字符滑动窗口切碎片。
- 严格 prompt + 兜底过滤：只收词/短语级术语，剔除整句、碎片、虚词、序号/标记。
- 全部 CPU 小模型(3b)，且只在"无活跃翻译任务"的空闲期跑，分批限速，绝不影响翻译。
- 所有自动结果 enabled=False，人工审核后才生效。
"""
import json
import os
import re
import time

import requests
from loguru import logger

from models import Term, TranslationMemory, Task as TaskModel

# 校准专用小模型（CPU 友好，不拖累翻译用的 27B）
CALIB_MODEL = os.getenv("TERM_CALIB_MODEL", "qwen2.5:3b")
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://ollama:11434/api/chat")
CALIB_TIMEOUT = int(os.getenv("TERM_CALIB_TIMEOUT", "180"))

LANG_NAME = {"Chinese": "中文", "Japanese": "日文", "English": "英文", "auto": "自动"}
ACTIVE_STATUS = ("pending", "queued", "running", "paused")


def _call_llm(system: str, user: str) -> str:
    """调用校准小模型（非流式），返回文本；失败返回空串。"""
    payload = {
        "model": CALIB_MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "stream": False,
        "temperature": 0.0,
        "options": {"num_predict": 1500},
    }
    try:
        resp = requests.post(OLLAMA_URL, json=payload, timeout=CALIB_TIMEOUT)
        resp.raise_for_status()
        return (resp.json().get("message", {}) or {}).get("content", "").strip()
    except Exception as e:
        logger.warning(f"[术语校准] LLM 调用失败: {e}")
        return ""


def _extract_json_array(text: str):
    if not text:
        return []
    text = re.sub(r"```(?:json)?", "", text).strip("` \n")
    m = re.search(r"\[.*\]", text, re.DOTALL)
    if not m:
        return []
    try:
        arr = json.loads(m.group(0))
        return arr if isinstance(arr, list) else []
    except Exception:
        return []


def _extract_json_obj(text: str):
    if not text:
        return None
    text = re.sub(r"```(?:json)?", "", text).strip("` \n")
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def is_idle(db) -> bool:
    """无活跃翻译任务才算空闲。"""
    try:
        active = db.query(TaskModel).filter(TaskModel.status.in_(ACTIVE_STATUS)).count()
        return active == 0
    except Exception:
        return False


# ── 兜底过滤（防 LLM 抽到碎片/标记/整句）──
_BAD_PREFIX = re.compile(r"^[\d\.\(\)\s×xX＊\*・\-—:：/／、，,。．\[\]【】]+")
_CJK = re.compile(r"[\u4e00-\u9fff\u3040-\u309f\u30a0-\u30ff]")
_SENT_PUNCT = re.compile(r"[。！？，、,.!?；;]")


def _valid_pair(src: str, tgt: str) -> bool:
    src = (src or "").strip()
    tgt = (tgt or "").strip()
    if not src or not tgt:
        return False
    if not (2 <= len(src) <= 20):        # 源术语词/短语级
        return False
    if not _CJK.search(src):             # 源必须有 CJK
        return False
    if _BAD_PREFIX.match(src):           # 不能以序号/标记开头
        return False
    if len(src) > 12 and _SENT_PUNCT.search(src):  # 长且含句读→像句子，丢
        return False
    if not (1 <= len(tgt) <= 30):        # 目标术语
        return False
    if len(tgt.strip("×＊*xX：:/／・-—.,。、 \t")) < 1:  # 目标是纯标记→丢
        return False
    return True


def _locate_pair(src: str, pairs):
    """定位术语来自哪个记忆对，返回 (user_id, target_lang)。"""
    for p in pairs:
        if src and src in (p.source_text or ""):
            return p.user_id, p.target_lang
    return None, None


_EXT_SYSTEM = (
    "你是专业翻译术语抽取助手。给定双语句对，抽取其中真正的【专业术语/专有名词对】。\n"
    "严格要求：\n"
    "1. 只抽词或短语级术语（源术语2-20字），绝不抽整句、半句、无意义字符片段。\n"
    "2. 排除普通词汇、虚词、代词、数字、标点、序号(如'3.')、标记符号(如'×：')。\n"
    "3. 必须是领域专业名词（如零件名/工艺术语/法规名/型号），不是随意切分的碎片。\n"
    "4. 源术语与目标术语必须语义对应，不能是两句开头的不相关片段。\n"
    "5. 没有合格术语就返回 []。\n"
    '只输出JSON数组，不要任何解释： [{"source":"源术语","target":"目标术语"}]'
)


def extract_candidates(db, limit=8) -> int:
    """从翻译记忆抽取术语候选，写入 enabled=False。返回新增条数。"""
    pairs = (
        db.query(TranslationMemory)
        .order_by(TranslationMemory.usage_count.desc(), TranslationMemory.id.desc())
        .limit(limit)
        .all()
    )
    if not pairs:
        return 0

    lines = []
    for p in pairs:
        s = (p.source_text or "").strip()[:120]
        t = (p.target_text or "").strip()[:120]
        lines.append(f"[{LANG_NAME.get(p.source_lang, p.source_lang)}→{LANG_NAME.get(p.target_lang, p.target_lang)}] 源:{s} 〓 译:{t}")
    user_msg = "请从以下双语句对抽取专业术语对：\n" + "\n".join(lines)

    raw = _call_llm(_EXT_SYSTEM, user_msg)
    arr = _extract_json_array(raw)

    added = 0
    for item in arr:
        if not isinstance(item, dict):
            continue
        src = str(item.get("source", "")).strip()
        tgt = str(item.get("target", "")).strip()
        if not _valid_pair(src, tgt):
            continue
        uid, tlang = _locate_pair(src, pairs)
        if not tlang:
            continue
        exists = db.query(Term).filter(
            Term.source_term == src,
            Term.target_lang == tlang,
        ).first()
        if exists:
            continue
        try:
            db.add(Term(
                user_id=uid,
                source_lang="auto",
                source_term=src,
                target_term=tgt,
                target_lang=tlang,
                category="llm-calibrated",
                enabled=False,
                review_status="",
            ))
            db.commit()
            added += 1
        except Exception:
            db.rollback()
    logger.info(f"[术语校准] 抽取候选：LLM返 {len(arr)} 条，过滤后新增 {added} 条")
    return added


_VERIFY_SYSTEM = (
    "你是翻译术语审核助手。判断术语译文是否准确、专业、语义对应。\n"
    "若目标术语是源术语的准确专业译法 → ok=true；"
    "若明显错误/不专业/不对应/是碎片或标记 → ok=false 并给出更佳译法。\n"
    '只输出JSON，不要解释： {"ok": true或false, "suggestion": "更佳译法或空字符串", "reason": "简述"}'
)


def verify_existing(db, limit=15) -> int:
    """校验已启用但未校验的术语，写 review_status=ok/suspect。返回校验条数。"""
    terms = (
        db.query(Term)
        .filter(Term.enabled == True)  # noqa: E712
        .filter((Term.review_status == "") | (Term.review_status.is_(None)))
        .limit(limit)
        .all()
    )
    verified = 0
    for t in terms:
        user = (
            f"源术语：{t.source_term}\n"
            f"目标术语：{t.target_term}\n"
            f"目标语言：{LANG_NAME.get(t.target_lang, t.target_lang)}"
        )
        raw = _call_llm(_VERIFY_SYSTEM, user)
        obj = _extract_json_obj(raw)
        if not obj:
            continue
        ok = bool(obj.get("ok"))
        note = str(obj.get("reason", "") or "")
        sugg = str(obj.get("suggestion", "") or "")
        if sugg:
            note = (note + " | 建议：" + sugg).strip(" |")
        t.review_status = "ok" if ok else "suspect"
        t.review_note = note[:256]
        try:
            db.commit()
            verified += 1
        except Exception:
            db.rollback()
        time.sleep(0.5)  # 限速，避免持续占 CPU
    logger.info(f"[术语校准] 校验术语：{verified} 条")
    return verified


def run_calibration(db, extract_limit=6, verify_limit=12) -> dict:
    """校准主入口：空闲才跑；先补充候选，再校验已有术语。"""
    if not is_idle(db):
        logger.info("[术语校准] 有活跃翻译任务，跳过本轮（避免抢占算力）")
        return {"skipped": "busy"}
    added = extract_candidates(db, limit=extract_limit)
    verified = verify_existing(db, limit=verify_limit)
    return {"added": added, "verified": verified}
