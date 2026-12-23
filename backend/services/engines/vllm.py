# Organization: zhanggaoming
"""vLLM 翻译引擎"""
import requests
from loguru import logger
from config import VLLM_URL, VLLM_MODEL, VLLM_API_KEY, VLLM_TIMEOUT
from .base import TranslateEngineBase

# ═══════════════════════════════════════════
# vLLM 引擎
# ═══════════════════════════════════════════

class VLLMEngine(TranslateEngineBase):
    """vLLM 翻译引擎（OpenAI 兼容 API，支持 SSE 流式）"""

    engine_name = "vLLM"

    def __init__(self):
        import os as _os
        self.url = _os.getenv("VLLM_URL", VLLM_URL)
        self.model = _os.getenv("VLLM_MODEL", VLLM_MODEL)
        self.api_key = _os.getenv("VLLM_API_KEY", VLLM_API_KEY)
        self.timeout = int(_os.getenv("VLLM_TIMEOUT", str(VLLM_TIMEOUT)))

    def translate(self, text: str, target_lang: str, source_lang: str = "auto", cancel_event=None) -> str:
        return self._translate_impl(text, target_lang, source_lang, cancel_event)

    def _build_headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self.api_key and self.api_key != "EMPTY":
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _build_payload(self, system_msg: str, text: str, use_stream: bool) -> dict:
        return {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": text},
            ],
            "temperature": 0.1,
            "top_p": 0.8,
            "max_tokens": 2048,
            "stream": use_stream,
        }

    def _parse_response(self, data: dict) -> str:
        # OpenAI 兼容格式: choices[0].message.content
        choices = data.get("choices") or []
        if not choices:
            return ""
        return (choices[0].get("message") or {}).get("content", "")

    def _parse_stream_chunk(self, data: dict) -> str:
        # SSE 流式: choices[0].delta.content
        choices = data.get("choices") or []
        if not choices:
            return ""
        return (choices[0].get("delta") or {}).get("content", "")

    def _stream_done(self, data: dict) -> bool:
        # vLLM 流式: finish_reason 不为空表示结束
        choices = data.get("choices") or []
        if not choices:
            return False
        finish = choices[0].get("finish_reason")
        return finish is not None and finish != ""

    def _record_metrics(self, elapsed: float) -> None:
        from metrics import record_vllm_call
        record_vllm_call(elapsed)