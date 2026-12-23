# Organization: zhanggaoming
"""
Ollama 翻译引擎
"""
import os as _os
import time
from loguru import logger
from config import OLLAMA_URL, OLLAMA_MODEL, OLLAMA_TIMEOUT
from .base import TranslateEngineBase

# ═══════════════════════════════════════════
# Ollama 引擎
# ═══════════════════════════════════════════

class OllamaEngine(TranslateEngineBase):
    """Ollama 翻译引擎（NDJSON 流式 API）"""

    engine_name = "Ollama"

    def __init__(self):
        self.url = _os.getenv("OLLAMA_URL", OLLAMA_URL)
        self.model = _os.getenv("OLLAMA_MODEL", OLLAMA_MODEL)
        self.timeout = int(_os.getenv("OLLAMA_TIMEOUT", str(OLLAMA_TIMEOUT or 600)))

    def translate(self, text: str, target_lang: str, source_lang: str = "auto", cancel_event=None, model: str = None) -> str:
        return self._translate_impl(text, target_lang, source_lang, cancel_event, model=model)

    def _build_payload(self, system_msg: str, text: str, use_stream: bool, model: str = None) -> dict:
        return {
            "model": model or self.model,
            "messages": [
                {"role": "system", "content": system_msg},
                {"role": "user", "content": text},
            ],
            "stream": use_stream,
            "temperature": 0.1,
            "top_p": 0.9,
            "options": {"num_predict": 4096},
        }

    def _parse_response(self, data: dict) -> str:
        return data.get("message", {}).get("content", "")

    def _parse_stream_chunk(self, data: dict) -> str:
        return data.get("message", {}).get("content", "")

    def _stream_done(self, data: dict) -> bool:
        return data.get("done", False)

    def _record_metrics(self, elapsed: float) -> None:
        try:
            from metrics import record_ollama_call
            record_ollama_call(elapsed)
        except Exception:
            pass
