"""Camada de abstração de LLM."""

from app.llm.base import LLMError, LLMProvider
from app.llm.factory import build_provider

__all__ = ["LLMError", "LLMProvider", "build_provider"]
