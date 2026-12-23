# Organization: zhanggaoming
"""翻译引擎工厂"""
import os
from loguru import logger
from .base import TranslateEngineBase
from .ollama import OllamaEngine
from .vllm import VLLMEngine


class TranslatorFactory:
    """翻译引擎工厂 — 从 os.environ 动态读取，支持运行时热切换"""

    @staticmethod
    def create_engine() -> TranslateEngineBase:
        engine = os.getenv("TRANSLATE_ENGINE", "ollama").lower()
        if engine == "ollama":
            return OllamaEngine()
        elif engine == "vllm":
            return VLLMEngine()
        else:
            raise ValueError(f"不支持的翻译引擎: {engine}")
