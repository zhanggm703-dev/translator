# Organization: zhanggaoming
"""翻译引擎基类 — 共享 prompt 构建、流式管线、结果清理"""
import re
import json
import time
from typing import Optional, Dict, Any
from loguru import logger
import requests


class TranslateEngineBase:
    """翻译引擎基类 — 子类只需实现 payload/headers/解析/指标"""

    @staticmethod
    def _detect_format(text: str) -> dict:
        """检测文本格式特征，返回 flags"""
        return {
            "has_markdown": bool(re.search(r'[#*>`\-\[\]|]', text)),
            "has_html": bool(re.search(r'</?[a-z][^>]*>', text, re.IGNORECASE)),
            "has_code": bool(re.search(r'```|def |function |class |import |const |let |var |<?php', text)),
            "is_all_caps": text == text.upper() and len(text) > 3,
        }

    @staticmethod
    def _build_system_prompt(text: str, target_lang: str) -> str:
        """构建翻译系统提示词（Ollama 和 vLLM 共用）"""
        fmt = TranslateEngineBase._detect_format(text)

        rules = [
            "- Output ONLY the translated text, nothing else.",
            "- Do NOT add explanations, notes, introductions, or commentary.",
            "- Do NOT repeat the source text or the instructions.",
            "- Preserve formatting, numbers, dates, and special characters exactly.",
        ]

        if fmt["has_html"]:
            rules.append(
                "- The text contains HTML. Translate ONLY the visible text content, "
                "keep all HTML tags and attributes unchanged."
            )
        elif fmt["has_markdown"]:
            rules.append(
                "- The text contains Markdown formatting. Translate the text content, "
                "keep all Markdown syntax (#, *, `, [], etc.) unchanged."
            )
        if fmt["has_code"]:
            rules.append(
                "- The text contains code. Do NOT translate code blocks, function names, "
                "variable names, or syntax. Only translate comments and surrounding text."
            )
        if fmt["is_all_caps"]:
            rules.append(
                "- The text is in ALL CAPS. Keep the translated output in appropriate case "
                "(not all caps unless needed)."
            )

        rules.append(f"- If the text is already entirely in {target_lang}, return it unchanged.")

        # 日语专用规则
        from services.translator import _japanese_rules
        jp_rules = _japanese_rules(target_lang)
        if jp_rules:
            rules.append(jp_rules)

        # 混合语言处理：明确告诉模型"保留全部内容，只翻非目标语言部分"
        rules.append(
            f"- IMPORTANT: The text may contain a mix of {target_lang} and other languages. "
            f"You MUST preserve ALL content — do NOT delete or omit anything. "
            f"Translate the non-{target_lang} parts to {target_lang}. "
            f"Copy the already-{target_lang} parts verbatim. "
            f"The output must mirror the input structure."
        )

        return (
            f"You are a professional translator. Translate the following text to {target_lang}.\n"
            f"Rules:\n" + "\n".join(rules)
        )

    @staticmethod
    def _clean_translation(text: str) -> str:
        """清理翻译结果中的泄露提示词（逐行处理，防止误删译文）"""
        if not text or not text.strip():
            return text

        lines = text.strip().split("\n")
        cleaned_lines = []
        skip_patterns = [
            r"^(you are a professional translator)",
            r"^(translate the following text)",
            r"^(do not rephrase)",
            r"^(do not add any extra)",
            r"^(return only the translated)",
            r"^(output only the translation)",
            r"^(rules[:\s])",
            r"^(only the translation)",
            r"^(你是一个专业的翻译)",
            r"^(将以下文本)",
            r"^(不要重新措辞)",
            r"^(不要添加任何额外)",
            r"^(仅返回翻译后的)",
            r"^(请仅输出翻译)",
            r"^(优先利用)",
            r"^(the translation is)",
            r"^(here is the translation)",
            r"^(翻译结果[：:])",
            r"^(translation[:\s])",
            r"^(note[:\s])",
            r"^(i've translated)",
            r"^(here's the translated)",
        ]

        for line in lines:
            stripped = line.strip()
            should_skip = False
            for pat in skip_patterns:
                if re.match(pat, stripped, re.IGNORECASE):
                    should_skip = True
                    break
            if not should_skip and stripped:
                cleaned_lines.append(stripped)

        result = "\n".join(cleaned_lines).strip()

        # 剥离模型幻觉的中文标记 [xxx：...] 格式
        result = re.sub(r'\[[\u4e00-\u9fff]{1,4}[：:][^\]]*\]', '', result)
        result = re.sub(r'\s+', ' ', result).strip()

        return result if result else text.strip()

    # ── 子类必须实现 ──

    def translate(self, text: str, target_lang: str, source_lang: str = "auto", cancel_event=None) -> str:
        raise NotImplementedError

    def _build_payload(self, system_msg: str, text: str, use_stream: bool, model: str = None) -> dict:
        raise NotImplementedError

    def _build_headers(self) -> dict:
        return {"Content-Type": "application/json"}

    def _parse_response(self, data: dict) -> str:
        raise NotImplementedError

    def _parse_stream_chunk(self, data: dict) -> str:
        raise NotImplementedError

    def _stream_done(self, data: dict) -> bool:
        raise NotImplementedError

    def _record_metrics(self, elapsed: float) -> None:
        pass

    # ── 共享的流式翻译管线 ──

    def _translate_impl(self, text: str, target_lang: str, source_lang: str = "auto", cancel_event=None, model: str = None) -> str:
        """统一的翻译管线：构建 prompt → 发请求 → 解析 → 清理"""
        system_msg = self._build_system_prompt(text, target_lang)
        use_stream = cancel_event is not None
        payload = self._build_payload(system_msg, text, use_stream, model=model)

        try:
            start = time.time()

            if use_stream:
                resp = requests.post(
                    self.url, json=payload, headers=self._build_headers(),
                    stream=True, timeout=(10, self.timeout),
                )
                resp.raise_for_status()

                chunks = []
                for raw_line in resp.iter_lines(decode_unicode=True):
                    if cancel_event and cancel_event.is_set():
                        resp.close()
                        raise Exception("翻译任务已取消")

                    if not raw_line:
                        continue

                    line = raw_line.strip()
                    if isinstance(line, bytes):
                        line = line.decode("utf-8")
                    if line.startswith("data: "):
                        line = line[6:]
                    if line == "[DONE]":
                        break

                    try:
                        data = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    if self._stream_done(data):
                        chunk = self._parse_stream_chunk(data)
                        if chunk:
                            chunks.append(chunk)
                        break

                    chunk = self._parse_stream_chunk(data)
                    if chunk:
                        chunks.append(chunk)

                result = "".join(chunks)

            else:
                resp = requests.post(
                    self.url, json=payload, headers=self._build_headers(),
                    timeout=self.timeout,
                )
                resp.raise_for_status()
                data = resp.json()
                result = self._parse_response(data)

            cleaned = self._clean_translation(result)
            self._record_metrics(time.time() - start)

            # 输出校验：检测翻译是否损坏了格式/占位符
            from services.validator import validate_translation
            is_valid, warnings = validate_translation(text, cleaned)
            if not is_valid:
                for w in warnings:
                    logger.warning(f"[输出校验] {w}")

            return cleaned

        except Exception as e:
            if "翻译任务已取消" in str(e):
                raise
            logger.warning(f"翻译请求失败: {e}")
            raise
